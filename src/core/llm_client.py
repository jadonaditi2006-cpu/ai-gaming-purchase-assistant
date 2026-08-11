"""
Shared LLM client helper.

Multiple modules (recommendations, price comparison, discount prediction)
need a simple "send a prompt, get text back" call. This centralizes the
provider dispatch (Ollama vs Anthropic) in one place instead of each
module reimplementing it - see src/core/config.py for the settings this
reads (LLM_PROVIDER, OLLAMA_BASE_URL, OLLAMA_MODEL, ANTHROPIC_API_KEY).

Returns None on any failure - every caller is expected to have a
sensible non-LLM fallback, same philosophy as purchase_advisor's
rule-based fallback.
"""
import os

import requests

from src.core.config import settings
from src.utils.logger import get_logger

logger = get_logger(__name__)

ANTHROPIC_MODEL = "claude-haiku-4-5-20251001"  # fast/cheap - these are all lightweight text tasks


def generate_text(prompt: str, max_tokens: int = 300) -> str | None:
    """Routes to whichever backend is configured and returns raw text, or None if unavailable/failed."""
    provider = (settings.LLM_PROVIDER or "ollama").lower()
    if provider == "ollama":
        return _call_ollama(prompt)
    return _call_anthropic(prompt, max_tokens)


def _call_ollama(prompt: str) -> str | None:
    try:
        resp = requests.post(
            f"{settings.OLLAMA_BASE_URL}/api/generate",
            json={"model": settings.OLLAMA_MODEL, "prompt": prompt, "stream": False},
            timeout=120,  # first call loads the model into memory, can be slow on CPU
        )
        resp.raise_for_status()
        return resp.json().get("response", "").strip() or None
    except requests.RequestException as e:
        logger.error(
            f"Ollama call failed ({e}). Is Ollama running? "
            f"Install from https://ollama.com and run: ollama pull {settings.OLLAMA_MODEL}"
        )
        return None


def _call_anthropic(prompt: str, max_tokens: int) -> str | None:
    api_key = settings.ANTHROPIC_API_KEY or os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        return None
    try:
        import anthropic

        client = anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model=ANTHROPIC_MODEL,
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text.strip() or None
    except Exception as e:
        logger.error(f"Anthropic call failed: {e}")
        return None