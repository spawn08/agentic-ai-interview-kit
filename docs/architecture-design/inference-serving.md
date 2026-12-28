---
title: Inference serving for agents
description: Size a multi-tenant inference service for long contexts, repeated tool calls and interactive traffic.
last_verified: 2026-12-28
---

import DesignFlow from '@site/src/components/DesignFlow';

# Inference serving for agents

[Design map](./design-map.md) · Advanced · [LLM fundamentals](../foundations/llm-fundamentals.md)

**Design prompt:** Short support chats and long document agents share a GPU fleet. Chat latency spikes every time a batch of documents arrives. What should you change before buying more GPUs?

Start with three clocks: **time to first token** (queueing and prompt processing dominate many workloads), **time between output tokens** (streaming responsiveness) and **time to verified task completion** (includes every model turn and tool wait). Optimizing the first can leave the third unchanged.

<DesignFlow title="One model turn · follow the latency budget" stages={[
  ['Scheduler', 'Check tenant limits. Share capacity between chat and batch queues.', 'Queue wait'],
  ['GPU worker', 'Process the prompt, then decode using local attention state.', 'First token + cadence'],
  ['Controller', 'Verify the answer or send a tool result back through admission.', 'Remaining deadline'],
]} failure="Every document agent resumes at the same moment." recovery="Bound the number of resumptions per tenant. Keep an interactive reservation, expire obsolete work and watch the age of the oldest batch job." />

## Size the workload, not the HTTP endpoint

Illustrative steady state: 10 tasks/s, four model calls per task including retries, 3,000 input tokens and 250 generated tokens per call on average. Assume no prefix reuse.

| Demand | Calculation | Why it matters |
|---|---|---|
| Calls | `10 × 4 = 40/s` | Fan-out and synchronized retries create bursts above this mean |
| Prompt processing | `40 × 3,000 = 120,000 tokens/s` | Long prompts compete for prefill time |
| Generation | `40 × 250 = 10,000 tokens/s` | Active sequences consume memory while decoding |
| Active calls | `40/s × 2 s = 80` at two seconds mean in service | Excludes time queued or waiting on external tools |

Do not add input and output throughput and divide by a headline tokens/s number. Replay the actual length distribution and concurrency on the chosen hardware. Measure sustained task throughput **while meeting both latency targets**. If a replica sustains two tasks/s at the target mix, five replicas cover the mean; six cover one replica loss at that load, not a traffic spike.

## Where did the memory go?

The **key/value (KV) cache** holds attention state for previous tokens. For a dense decoder with full attention, rough unsharded bytes per sequence are:

`2 × layers × KV heads × head dimension × cached tokens × bytes per element`

With 32 layers, 8 KV heads, dimension 128, 8,192 tokens and two-byte elements, that is **1 GiB per sequence** before allocator overhead, model weights and workspaces. Use KV heads, not query heads. Shared prefixes, sliding windows, sharding and different attention architectures change this estimate.

## Choose the intervention from the trace

| Observation | First experiment | Trade-off to verify |
|---|---|---|
| Long prompts stall active streams | Chunk prefill and interleave with decode; admit new sequences as others finish | Smaller chunks may increase prompt latency |
| Repeated tool schemas dominate input | Keep the stable prefix first; partition prefix reuse by trust boundary and model revision | Cache hits skip matching prompt work, not generation; measure cold starts too |
| Agents wait minutes for tools | Release active slots, persist logical state and rebuild context on resume | Recomputing a prefix can be cheaper than pinning scarce memory |
| Bursts from one tenant crowd out others | Per-tenant token budgets, bounded queues and reserved interactive capacity | Add aging or minimum background service to avoid starvation |
| Prefill and decode need different scaling | Benchmark separate pools and KV transfer against a colocated baseline | Network transfer and additional queues may erase gains |

**Managed API variant:** You control routing, prompt size, deadlines and backpressure, not the provider's GPU scheduler. Queue nonurgent work instead of retrying throttled calls immediately. Do not route to an alternate region or model unless policy and [release tests](./model-release-pipeline.md) allow it.

## Prove the change

Replay a long-document burst into steady chat traffic, then remove a replica. Compare p95 first-token and inter-token latency by queue, deadline misses, cache reuse and completed tasks per GPU-hour. Count canceled work in spend. If chat improves only because the background queue grows without bound, reject the change.

**Implementation references:** vLLM documents [automatic prefix caching](https://docs.vllm.ai/en/latest/features/automatic_prefix_caching/) and [experimental disaggregated prefill](https://docs.vllm.ai/en/latest/features/disagg_prefill/). Check the version you deploy. For the application layer, see the [LLM gateway project](../projects/llm-gateway.md).
