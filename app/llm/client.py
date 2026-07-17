"""
Minimal, provider-agnostic LLM client. Any provider exposing an
OpenAI-compatible /chat/completions endpoint works (Groq, OpenRouter,
together.ai, local vLLM, etc.) -- set env vars accordingly. We deliberately
do NOT hardcode one vendor's SDK so grading/running this doesn't require a
specific paid account.

Env vars:
  LLM_BASE_URL   e.g. https://api.groq.com/openai/v1  (Groq)
                   or  https://openrouter.ai/api/v1    (OpenRouter)
  LLM_API_KEY    provider API key
  LLM_MODEL      e.g. "llama-3.1-8b-instant" (Groq) or "openai/gpt-4o-mini" (OpenRouter)
"""
from __future__ import annotations
import os
import requests

DEFAULT_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1")
DEFAULT_MODEL = os.environ.get("LLM_MODEL", "llama-3.1-8b-instant")
API_KEY = os.environ.get("LLM_API_KEY", "")

TIMEOUT_SECONDS = 30


class LLMCallError(Exception):
    """Raised on network/HTTP failure talking to the LLM provider (distinct
    from a *parseable-but-invalid* response, which is handled by the caller
    via retry/repair rather than an exception)."""


def call_llm(system_prompt: str, user_prompt: str, temperature: float = 0.4) -> str:
    if not API_KEY:
        raise LLMCallError(
            "LLM_API_KEY is not set. Set it in your environment (see .env.example) "
            "before calling the generation endpoint."
        )
    url = f"{DEFAULT_BASE_URL.rstrip('/')}/chat/completions"
    payload = {
        "model": DEFAULT_MODEL,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=TIMEOUT_SECONDS)
        resp.raise_for_status()
    except requests.RequestException as e:
        raise LLMCallError(f"LLM request failed: {e}") from e

    data = resp.json()
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as e:
        raise LLMCallError(f"Unexpected LLM response shape: {data}") from e
