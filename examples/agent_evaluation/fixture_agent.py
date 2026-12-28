from eval_framework.metrics import AgentOutput


async def run(text: str) -> AgentOutput:
    return AgentOutput(response=text, latency_ms=12, step_count=1)
