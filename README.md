<p align="center">
  <img src="static/img/logo.svg" width="84" height="84" alt="" />
</p>
<h1 align="center">Agentic AI Interview Kit</h1>
<p align="center">
  Practice designing, building and debugging AI agents.<br />
  Follow a request from the architecture diagram to the Python that handles it.
</p>
<p align="center">
  <a href="https://spawn08.github.io/agentic-ai-interview-kit/"><strong>Read the guide</strong></a> ·
  <a href="docs/projects/build-map.md">Explore projects</a> ·
  <a href="docs/interview-questions/agent-architecture-qa.md">Practice questions</a> ·
  <a href="https://github.com/spawn08/agentic-ai-interview-kit/issues">Report an issue</a>
</p>
<p align="center">
  <a href="https://github.com/spawn08/agentic-ai-interview-kit/actions/workflows/content-check.yml"><img alt="Content checks" src="https://github.com/spawn08/agentic-ai-interview-kit/actions/workflows/content-check.yml/badge.svg" /></a>
  <img alt="Nine projects" src="https://img.shields.io/badge/projects-9-5b21b6" />
  <img alt="Node 20 or newer" src="https://img.shields.io/badge/Node-20%2B-334155" />
  <img alt="Python 3.11 for project walkthroughs" src="https://img.shields.io/badge/Python-3.11-0f766e" />
</p>

## Start with a decision

**Two customers ask where their orders are.** The intent router is equally confident in both cases, but only one order exists. What should the assistant say, and which component should decide?

Run the [customer support project](docs/projects/customer-support-agent.md) to see five synthetic conversations, including a lookup that ends in human review. With Python 3.11 or 3.12 in an activated virtual environment, start from the repository root:

```bash
cd examples/customer_support
python -m pip install -r requirements.txt
python -m support
python -m unittest discover -s tests -v
```

The default demo needs **no API key**. Follow [the graph](examples/customer_support/support/graph.py) into [the use cases](examples/customer_support/support/application.py), then inspect [the tests](examples/customer_support/tests/test_graph.py). For a standard-library-only exercise, try [SOC alert routing](docs/projects/clean-architecture.md).

## Choose a learning path

| Goal | Read | Practice |
| --- | --- | --- |
| Explain the agent loop | [What is an agent?](docs/core-concepts/what-are-agents.md) | [Trace a tool call](docs/implementations/tool-calling-agent.md) |
| Improve answer quality | [Context engineering](docs/core-concepts/context-engineering.md) | [Evaluate a run](docs/implementations/evaluation-harness.md) |
| Prepare for system design | [Architecture map](docs/architecture-design/design-map.md) | [Run a design lab](docs/architecture-design/design-labs.md) |
| Defend a release decision | [Security review](docs/cybersecurity/overview.md) | [Rehearse an incident](docs/cybersecurity/incident-exercise.md) |

## Nine projects, nine design questions

Each walkthrough connects runtime steps, source files and failure paths. Open the **guide** on the site for rendered diagrams and listings, or browse **Python** here. Use a separate environment per project. Live paths may require services, model downloads or paid APIs.

| Guide | Python | Interview prompt |
| --- | --- | --- |
| [Customer support](https://spawn08.github.io/agentic-ai-interview-kit/projects/customer-support-agent) | [Source](examples/customer_support/) | When should a confident agent escalate? |
| [Deep research](https://spawn08.github.io/agentic-ai-interview-kit/projects/research-agent) | [Source](examples/research_agent/) | When is another search worth its cost? |
| [Code assistant](https://spawn08.github.io/agentic-ai-interview-kit/projects/code-assistant-agent) | [Source](examples/code_assistant/) | What survives a failed edit? |
| [Data pipeline](https://spawn08.github.io/agentic-ai-interview-kit/projects/data-pipeline-agent) | [Source](examples/data_pipeline/) | Can finance independently reproduce the total? |
| [LLM gateway](https://spawn08.github.io/agentic-ai-interview-kit/projects/llm-gateway) | [Source](examples/llm_gateway/) | Who pays for the losing request in a race? |
| [Evaluation framework](https://spawn08.github.io/agentic-ai-interview-kit/projects/agent-evaluation-framework) | [Source](examples/agent_evaluation/) | Is a missing score a regression or a broken run? |
| [Temporal orchestration](https://spawn08.github.io/agentic-ai-interview-kit/projects/multi-agent-orchestration) | [Source](examples/multi_agent_orchestration/) | What happens when approval outlives the worker? |
| [Production RAG](https://spawn08.github.io/agentic-ai-interview-kit/projects/production-rag-engine) | [Source](examples/production_rag/) | Can a retrieved passage be absent from the answer context? |
| [Event-driven agent](https://spawn08.github.io/agentic-ai-interview-kit/projects/event-driven-agent) | [Source](examples/event_agent/) | What happens if a consumer crashes before commit? |

### Review the trust boundaries

Trace one request across [workload identity](docs/cybersecurity/agent-identity-infrastructure.md), [secure memory](docs/cybersecurity/secure-memory-architecture.md), [data governance](docs/cybersecurity/data-governance.md) and [security observability](docs/cybersecurity/enterprise-security-observability.md). The guides distinguish what the demo implements from what a production deployment must enforce.

## Run the documentation locally

Use [Node.js 20+](https://nodejs.org/) and npm. Python 3 is also needed for the content checks.

```bash
git clone https://github.com/spawn08/agentic-ai-interview-kit.git
cd agentic-ai-interview-kit
npm ci
npm start
```

Open [the local site](http://localhost:3000/agentic-ai-interview-kit/). Docusaurus renders the Markdown, Mermaid diagrams and Python listings directly from the checkout.

## Contribute

Edit prose in [`docs/`](docs/), runnable projects in [`examples/`](examples/) and navigation in [`sidebars.ts`](sidebars.ts). Change the Python file rather than copying it into Markdown. Include a reproducible failure case and run the relevant offline check before opening a pull request.

```bash
npm test
npm run check:content
npm run typecheck
npm run build
npm run serve
```

The production build is written to `build/`. See [CI](.github/workflows/content-check.yml) for the Python environments and [Docusaurus configuration](docusaurus.config.ts) for GitHub Pages settings. Maintainers can deploy with `USE_SSH=true npm run deploy` from an authorized checkout.

License: MIT, as declared in [`package.json`](package.json).
