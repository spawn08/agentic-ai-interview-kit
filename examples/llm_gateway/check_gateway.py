"""Load the ASGI app with fixture rates and test circuit isolation offline."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from model_gateway.breaker import CircuitBreakerRegistry

with TemporaryDirectory() as folder:
    pricing = Path(folder) / "rates.json"
    pricing.write_text(
        json.dumps(
            {
                name: {"in_per_1m": 1, "out_per_1m": 2}
                for name in ("openai", "azure_openai", "anthropic")
            }
        )
    )
    os.environ.update(
        GATEWAY_PRICING_FILE=str(pricing),
        AGENT_MODEL="standard",
        AGENT_MODEL_REASONING="standard",
        AGENT_MODEL_FAST="fast",
        AGENT_MODEL_ALT="alt",
        AGENT_MODEL_ALT_FAST="alt-fast",
    )
    from llm_gateway import app
    from model_gateway.routes import MODEL_PROVIDER_MAP

    assert "/v1/chat/completions" in app.openapi()["paths"]
    assert MODEL_PROVIDER_MAP["standard"] == ["openai", "azure_openai"]

registry = CircuitBreakerRegistry()
primary = registry.get("openai")
with patch("model_gateway.breaker.time.time", return_value=100) as clock:
    for _ in range(primary.min_requests):
        primary.record_failure()
    assert not primary.allow_request()
    assert registry.get("azure_openai").allow_request()
    clock.return_value += primary.cooldown_seconds
    assert primary.allow_request() and not primary.allow_request()
    primary.record_success()
    assert primary.allow_request()
print("App schema, merged routes and circuit isolation OK")
