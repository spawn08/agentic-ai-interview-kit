from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from .config import (
    LLM_HOURLY_BUDGET_USD,
    OPENAI_MODEL,
    PRICING_INPUT_PER_MILLION,
    PRICING_OUTPUT_PER_MILLION,
    logger,
)
from .rules import RuleMatch
from .windows import ServiceState


class RecommendedAction(BaseModel):
    """A single remediation action recommended by the LLM."""

    action_type: str  # "restart_service", "scale_up", "rollback_deploy", etc.
    target: str  # service or resource name
    parameters: dict[str, Any] = Field(default_factory=dict)
    urgency: str = "medium"  # "low", "medium", "high", "critical"
    reasoning: str = ""


class Analysis(BaseModel):
    """Structured output from the LLM reasoner."""

    summary: str
    root_cause_hypothesis: str
    confidence: float = Field(ge=0.0, le=1.0)
    recommended_actions: list[RecommendedAction] = Field(default_factory=list)
    reasoning_chain: str = ""
    additional_investigation: list[str] = Field(default_factory=list)


@dataclass
class PastIncident:
    """Historical incident for context injection."""

    service: str
    timestamp: datetime
    root_cause: str
    resolution: str
    symptoms: list[str]


ANALYSIS_SYSTEM_PROMPT = """\
You are an expert Site Reliability Engineer analyzing infrastructure events.
Your role is ADVISORY ONLY. You analyze patterns and recommend actions.
You do NOT execute actions -- that is handled by a separate system with
safety guardrails.

You will receive:
1. Current service state (metrics, alerts, deploys, incidents)
2. Rule engine matches (what deterministic rules flagged)
3. Historical context (similar past incidents and their resolutions)

Your job:
- Identify the most likely root cause
- Assess confidence in your hypothesis (0.0-1.0)
- Recommend specific remediation actions from the ALLOWED ACTIONS list
- Explain your reasoning step by step

ALLOWED ACTIONS (only recommend from this list):
- notify_oncall: Page the on-call engineer
- create_incident: Create a new incident ticket
- scale_up: Increase replica count (params: target_replicas)
- enable_circuit_breaker: Activate circuit breaker on downstream calls
- increase_timeout: Increase request timeout (params: timeout_ms)
- restart_service: Rolling restart of service pods
- rollback_deploy: Revert to the previous deployment version
- drain_traffic: Gradually remove traffic from the service

CRITICAL RULES:
- NEVER recommend rollback_deploy if the last deploy is older than 24 hours
- NEVER recommend restart_service if you are not at least 0.7 confident
- ALWAYS recommend notify_oncall alongside any restart or rollback
- If unsure, recommend create_incident + notify_oncall and STOP there

Respond ONLY with valid JSON matching the Analysis schema.
"""


class LLMReasoner:
    """Uses an LLM to analyze complex event patterns and recommend actions.

    The LLM sees: service state (metrics, alerts, deploys), rule matches,
    historical context (what happened last time this pattern occurred),
    and the available remediation actions. It produces a structured analysis.

    Why not let the LLM call tools directly:
    The LLM's role is ADVISORY. It analyzes and recommends, but the Action
    Engine (Step 5) decides whether to execute. This separation is critical
    for safety. The LLM can suggest "restart the service" but cannot do it
    unilaterally. This design means a hallucinated action recommendation
    gets caught by the Action Engine's safety checks before anything happens
    in production.
    """

    def __init__(self, openai_client: AsyncOpenAI, model: str = OPENAI_MODEL):
        self._client = openai_client
        self._model = model
        self._total_cost_usd = 0.0
        self._hourly_call_count = 0
        self._hour_start = time.monotonic()

    async def analyze(
        self,
        state: ServiceState,
        rule_matches: list[RuleMatch],
        historical_context: list[PastIncident],
    ) -> Optional[Analysis]:
        """Analyze service state and return structured recommendations.

        Returns None if the hourly LLM budget has been exceeded.
        """
        # Budget enforcement: reset hourly counter if needed
        elapsed = time.monotonic() - self._hour_start
        if elapsed > 3600:
            self._hourly_call_count = 0
            self._total_cost_usd = 0.0
            self._hour_start = time.monotonic()

        if self._total_cost_usd >= LLM_HOURLY_BUDGET_USD:
            logger.warning(
                "llm_budget_exceeded", cost=self._total_cost_usd, budget=LLM_HOURLY_BUDGET_USD
            )
            return None

        user_prompt = self._build_prompt(state, rule_matches, historical_context)

        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                temperature=0.0,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": ANALYSIS_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
            )

            # Track cost: cost = (in_tokens*p_in + out_tokens*p_out) / 1_000_000 (rates from your pricing config)
            usage = response.usage
            if usage:
                cost = (
                    usage.prompt_tokens * PRICING_INPUT_PER_MILLION
                    + usage.completion_tokens * PRICING_OUTPUT_PER_MILLION
                ) / 1_000_000
                self._total_cost_usd += cost

            self._hourly_call_count += 1

            raw = response.choices[0].message.content
            analysis = Analysis.model_validate_json(raw)

            logger.info(
                "llm_analysis_complete",
                service=state.service,
                confidence=analysis.confidence,
                actions=len(analysis.recommended_actions),
                cost_usd=f"{self._total_cost_usd:.4f}",
            )
            return analysis

        except Exception as exc:
            logger.error("llm_analysis_failed", error=str(exc), service=state.service)
            return None

    @staticmethod
    def _build_prompt(
        state: ServiceState, matches: list[RuleMatch], history: list[PastIncident]
    ) -> str:
        """Assemble the user prompt with all available context."""
        sections = ["== CURRENT SERVICE STATE ==", state.to_prompt_text(), ""]

        sections.append("== RULE ENGINE MATCHES ==")
        for m in matches:
            sections.append(f"  - [{m.severity.value}] {m.rule_name}: {m.description}")
        sections.append("")

        sections.append("== HISTORICAL CONTEXT ==")
        if history:
            for h in history[:5]:
                sections.append(f"  Past incident ({h.timestamp.date()}):")
                sections.append(f"    Root cause: {h.root_cause}")
                sections.append(f"    Resolution: {h.resolution}")
                sections.append(f"    Symptoms: {', '.join(h.symptoms)}")
        else:
            sections.append("  No similar past incidents found.")

        sections.append("")
        sections.append("Analyze the above and provide your assessment as JSON.")
        return "\n".join(sections)
