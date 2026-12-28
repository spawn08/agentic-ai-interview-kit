import os

from dotenv import load_dotenv

load_dotenv()

from openai import OpenAI

MODEL_FAST = os.environ["AGENT_MODEL_FAST"]

# Point the SDK at the gateway instead of OpenAI directly
client = OpenAI(base_url="http://localhost:8000/v1", api_key="unused")

response = client.chat.completions.create(
    model=MODEL_FAST,
    messages=[{"role": "user", "content": "Explain circuit breakers in distributed systems"}],
    temperature=0,
)

print(response.choices[0].message.content)
print(f"Provider: {response.gateway_metadata['provider']}")
print(f"Cost: ${response.gateway_metadata['cost_usd']:.4f}")
print(f"Cache hit: {response.gateway_metadata['cache_hit']}")
