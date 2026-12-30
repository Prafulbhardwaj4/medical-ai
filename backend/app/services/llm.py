"""One chat call, two providers. Switch with LLM_PROVIDER=groq or sarvam; no code change."""
import asyncio
import random
import re

import httpx

from app.config import settings

PROVIDERS = {
    "groq": {"url": "https://api.groq.com/openai/v1/chat/completions", "key": "GROQ_API_KEY",
             "model": "openai/gpt-oss-120b", "extra": {"reasoning_effort": "low"}},
    # thinking off: its tokens are billed as output and count against max_tokens
    "sarvam": {"url": "https://api.sarvam.ai/v2/chat/completions", "key": "SARVAM_API_KEY",
               "model": "sarvam-105b", "extra": {"reasoning_effort": "none"}},
}


USAGE = {"prompt_tokens": 0, "completion_tokens": 0}  # running total, for the evaluation's cost line


class LLMError(Exception):
    """Never carries a response body: it can echo patient words."""


async def chat(system: str, user: str, *, max_tokens: int = 4000, timeout: float = 45.0) -> str:
    name = (settings.LLM_PROVIDER or "groq").strip().lower()
    provider = PROVIDERS.get(name)
    if not provider:
        raise LLMError("LLM_PROVIDER must be 'groq' or 'sarvam'")
    payload = {"model": settings.LLM_MODEL or provider["model"], "temperature": 0.1, "max_tokens": max_tokens,
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
               **provider["extra"]}
    headers = {"Authorization": f"Bearer {getattr(settings, provider['key'])}"}

    async with httpx.AsyncClient(timeout=timeout) as client:
        for attempt in range(3):
            backoff = 2 ** attempt + random.random()
            try:
                response = await client.post(provider["url"], headers=headers, json=payload)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:  # nothing reached the provider
                if attempt == 2:
                    raise LLMError(f"{name} is unreachable ({type(e).__name__})") from None
                await asyncio.sleep(backoff)
                continue
            except httpx.HTTPError as e:  # a read timeout is not retried: the doctor is waiting
                raise LLMError(f"{name} request failed ({type(e).__name__})") from None
            if response.status_code not in (429, 502, 503, 504) or attempt == 2:
                break
            if response.status_code == 429:
                wait = re.search(r"try again in ([\d.]+)s", response.text)
                backoff = min(float(wait.group(1)) + 1 if wait else 10, 20) + random.random()
            await asyncio.sleep(backoff)

    if response.status_code != 200:
        raise LLMError(f"{name} API error {response.status_code}")
    for key in USAGE:
        USAGE[key] += int((response.json().get("usage") or {}).get(key) or 0)
    choice = response.json()["choices"][0]
    if choice.get("finish_reason") == "length":  # a cut-off note could lose a stop instruction
        raise LLMError(f"{name} reply was cut off")
    return (choice["message"].get("content") or "").strip()