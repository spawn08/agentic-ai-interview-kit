from __future__ import annotations

import json
import math
import os

from dotenv import load_dotenv
from pydantic import BaseModel, Field

load_dotenv()

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# One env var per routing role; there are no hardcoded model IDs in this file.
MODEL = os.environ["AGENT_MODEL"]
MODEL_FAST = os.environ["AGENT_MODEL_FAST"]
MODEL_REASONING = os.environ["AGENT_MODEL_REASONING"]
MODEL_ALT = os.environ["AGENT_MODEL_ALT"]
MODEL_ALT_FAST = os.environ["AGENT_MODEL_ALT_FAST"]


REQUIRED_PRICING_PROVIDERS = ("openai", "anthropic", "azure_openai")


def _parse_rate(provider: str, key: str, value: object, path: str) -> float:
    """Parse one rate; reject placeholders, booleans, NaN/inf and negatives. No fallback value."""
    fix = f"edit {path} and enter the current rate from the vendor's pricing page"
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise SystemExit(f"Pricing for '{provider}.{key}' must be a number, got {value!r}; {fix}.")
    try:
        rate = float(value)
    except ValueError:
        raise SystemExit(
            f"Pricing for '{provider}.{key}' is not numeric ({value!r}); {fix}."
        ) from None
    if not math.isfinite(rate) or rate < 0:
        raise SystemExit(
            f"Pricing for '{provider}.{key}' must be a finite, non-negative number, got {value!r}; {fix}."
        )
    return rate


def load_pricing(path: str | None = None) -> dict[str, dict[str, float]]:
    """Load per-provider token prices (USD per 1M tokens) from an explicit JSON file.

    Exits with a clear message when the file is missing, malformed, or any rate is
    not a non-negative number. Placeholders are never replaced with invented prices.
    """
    path = path or os.environ.get("GATEWAY_PRICING_FILE", "")
    if not path:
        raise SystemExit("GATEWAY_PRICING_FILE is not set; point it at your pricing JSON file.")
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    except OSError as exc:
        raise SystemExit(f"Cannot read pricing file {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Pricing file {path} is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise SystemExit(f"Pricing file {path} must be a JSON object keyed by provider name.")
    pricing: dict[str, dict[str, float]] = {}
    for provider in REQUIRED_PRICING_PROVIDERS:
        entry = raw.get(provider)
        if not isinstance(entry, dict):
            raise SystemExit(f"Pricing file {path} has no entry for provider '{provider}'.")
        pricing[provider] = {
            key: _parse_rate(provider, key, entry.get(key), path)
            for key in ("in_per_1m", "out_per_1m")
        }
    return pricing


PRICING = load_pricing()


class ProviderConfig(BaseModel):
    """Configuration for a single LLM provider."""

    name: str
    base_url: str
    api_key: str = ""
    models: list[str] = Field(default_factory=list)
    price_in_per_1m: float  # USD per 1M input tokens -- from pricing config, no default
    price_out_per_1m: float  # USD per 1M output tokens -- from pricing config, no default
    rpm_limit: int = 500
    tpm_limit: int = 150_000
    timeout_seconds: float = 30.0
    max_retries: int = 2

    # Headers and auth style vary by provider
    auth_header: str = "Authorization"
    auth_prefix: str = "Bearer"

    def auth_headers(self) -> dict[str, str]:
        """Return the authentication headers for this provider."""
        return {
            self.auth_header: f"{self.auth_prefix} {self.api_key}",
            "Content-Type": "application/json",
        }


# ---------------------------------------------------------------------------
# Provider Registry
# ---------------------------------------------------------------------------

PROVIDER_CONFIGS: dict[str, ProviderConfig] = {
    "openai": ProviderConfig(
        name="openai",
        base_url="https://api.openai.com/v1",
        api_key=os.getenv("OPENAI_API_KEY", ""),
        models=[
            MODEL,
            MODEL_FAST,
            MODEL_REASONING,
        ],
        price_in_per_1m=PRICING["openai"]["in_per_1m"],
        price_out_per_1m=PRICING["openai"]["out_per_1m"],
        rpm_limit=500,
        tpm_limit=150_000,
        timeout_seconds=30.0,
    ),
    "anthropic": ProviderConfig(
        name="anthropic",
        base_url="https://api.anthropic.com/v1",
        api_key=os.getenv("ANTHROPIC_API_KEY", ""),
        models=[
            MODEL_ALT,
            MODEL_ALT_FAST,
        ],
        price_in_per_1m=PRICING["anthropic"]["in_per_1m"],
        price_out_per_1m=PRICING["anthropic"]["out_per_1m"],
        rpm_limit=400,
        tpm_limit=100_000,
        timeout_seconds=60.0,
        auth_header="x-api-key",
        auth_prefix="",
    ),
    "azure_openai": ProviderConfig(
        name="azure_openai",
        base_url=os.getenv("AZURE_OPENAI_ENDPOINT", "https://your-resource.openai.azure.com"),
        api_key=os.getenv("AZURE_OPENAI_API_KEY", ""),
        models=[MODEL, MODEL_FAST],
        price_in_per_1m=PRICING["azure_openai"]["in_per_1m"],
        price_out_per_1m=PRICING["azure_openai"]["out_per_1m"],
        rpm_limit=300,
        tpm_limit=120_000,
        timeout_seconds=30.0,
        auth_header="api-key",
        auth_prefix="",
    ),
}


# Model-to-provider mapping with fallback ordering.
# The first provider in the list is the primary; others are fallbacks.
# Roles may share a model ID (e.g. MODEL == MODEL_FAST); provider lists are merged
# with setdefault and de-duplicated so no fallback is lost to a dict-key collision.
def build_model_provider_map(routes: list[tuple[str, list[str]]]) -> dict[str, list[str]]:
    merged: dict[str, list[str]] = {}
    for model_id, providers in routes:
        slot = merged.setdefault(model_id, [])
        for provider in providers:
            if provider not in slot:
                slot.append(provider)
    return merged


MODEL_PROVIDER_MAP: dict[str, list[str]] = build_model_provider_map(
    [
        (MODEL, ["openai", "azure_openai"]),
        (MODEL_FAST, ["openai", "azure_openai"]),
        (MODEL_REASONING, ["openai"]),
        (MODEL_ALT, ["anthropic"]),
        (MODEL_ALT_FAST, ["anthropic"]),
    ]
)


class ProviderRegistry:
    """Resolve model names to provider configurations with fallback ordering."""

    def __init__(
        self,
        configs: dict[str, ProviderConfig] | None = None,
        model_map: dict[str, list[str]] | None = None,
    ) -> None:
        self._configs = configs or PROVIDER_CONFIGS
        self._model_map = model_map or MODEL_PROVIDER_MAP

    def resolve(self, model: str) -> list[ProviderConfig]:
        """Return an ordered list of provider configs for a model.

        The first entry is the preferred provider; subsequent entries are
        fallbacks used when the primary is rate-limited or circuit-broken.

        Raises:
            ValueError: If the model is not registered.
        """
        provider_names = self._model_map.get(model)
        if not provider_names:
            raise ValueError(
                f"Unknown model '{model}'. Registered models: {sorted(self._model_map.keys())}"
            )
        providers = []
        for name in provider_names:
            config = self._configs.get(name)
            if config and config.api_key:
                providers.append(config)
        if not providers:
            raise ValueError(f"No configured providers with API keys for model '{model}'.")
        return providers

    def get_provider(self, name: str) -> ProviderConfig:
        """Return a specific provider config by name."""
        config = self._configs.get(name)
        if not config:
            raise ValueError(f"Unknown provider '{name}'.")
        return config

    def all_models(self) -> list[str]:
        """Return all registered model names."""
        return sorted(self._model_map.keys())
