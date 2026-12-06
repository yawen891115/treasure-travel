"""The Claude client for the tool-calling planner. Tests use app/tests/fake_llm.py instead."""

import os


class ClaudeLLM:
    """Thin wrapper around the Anthropic Messages API (reads ANTHROPIC_API_KEY)."""

    def __init__(self, model=None, max_tokens=4096):
        import anthropic

        self.client = anthropic.Anthropic(timeout=60.0, max_retries=1)
        self.model = model or os.environ.get("LLM_MODEL")
        if not self.model:
            raise ValueError("Set LLM_MODEL to a model ID available in your Anthropic account")
        self.max_tokens = max_tokens

    def respond(self, system, messages, tools):
        kwargs = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system,
            "messages": messages,
        }
        if tools:
            kwargs["tools"] = tools
        return self.client.messages.create(**kwargs)
