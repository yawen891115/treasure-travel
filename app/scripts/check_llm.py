"""Check that your Claude API key and model ID work. It makes one small billable call.

python app/scripts/check_llm.py        (reads ANTHROPIC_API_KEY and LLM_MODEL from .env)
"""

import os
import sys
from pathlib import Path

import anthropic
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
if not os.environ.get("ANTHROPIC_API_KEY", "").startswith("sk-ant-"):
    sys.exit("Set ANTHROPIC_API_KEY in .env (it starts with sk-ant-).")
model = os.environ.get("LLM_MODEL")
if not model:
    sys.exit("Set LLM_MODEL to a model ID available in your Anthropic account.")

response = anthropic.Anthropic().messages.create(
    model=model,
    max_tokens=300,
    messages=[{"role": "user", "content": "In one sentence: what is a good rainy-day activity?"}],
)
print(f"model: {model}")
print("reply:", " ".join(b.text for b in response.content if b.type == "text"))
usage = response.usage
print(f"tokens: in={usage.input_tokens} out={usage.output_tokens}")
price_in, price_out = os.environ.get("PRICE_IN_PER_MTOK"), os.environ.get("PRICE_OUT_PER_MTOK")
if price_in and price_out:
    cost = (usage.input_tokens * float(price_in) + usage.output_tokens * float(price_out)) / 1e6
    print(f"cost at your prices: ${cost:.5f}")
