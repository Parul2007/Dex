"""Picks the language model from whichever API key is set."""

import os
from functools import lru_cache

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"

# provider: (key, model for short jobs, model for writing SQL and code)
MODELS = {
    "gemini": ("GEMINI_API_KEY", "gemini-3.5-flash-lite", "gemini-3.5-flash-lite"),
    "openai": ("OPENAI_API_KEY", "gpt-5.6-luna", "gpt-5.6-terra"),
    "anthropic": ("ANTHROPIC_API_KEY", "claude-haiku-4-5", "claude-sonnet-5"),
}


class MissingKeyError(RuntimeError):
    pass


def provider() -> str:
    for name, (key, *_) in MODELS.items():
        if os.getenv(key):
            return name
    raise MissingKeyError(
        "No API key found. Set GEMINI_API_KEY (free), OPENAI_API_KEY or ANTHROPIC_API_KEY in .env"
    )


@lru_cache
def get_llm(job: str = "simple"):
    """job is "simple" (routing, wording answers) or "write" (SQL and pandas code)."""
    name = provider()
    key, simple, write = MODELS[name]
    model = os.getenv("DEX_MODEL") or (write if job == "write" else simple)

    if name == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(model=model, max_retries=5, timeout=90)

    from langchain_openai import ChatOpenAI

    extra = {"base_url": GEMINI_URL} if name == "gemini" else {}
    return ChatOpenAI(model=model, api_key=os.environ[key], max_retries=5, timeout=90, **extra)


def text_of(message) -> str:
    """The text of a reply. Some models return it as a list of parts."""
    if isinstance(message.content, str):
        return message.content.strip()
    return "".join(p.get("text", "") for p in message.content if isinstance(p, dict)).strip()


def strip_fence(text: str) -> str:
    """Remove the ```sql or ```python wrapper that models often add."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        text = text.rsplit("```", 1)[0]
    return text.strip()
