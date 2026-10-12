import json
import logging

from openai import APIConnectionError, APITimeoutError, InternalServerError, OpenAI, RateLimitError

import config
from utils.retry import retry

log = logging.getLogger("llm.client")

_client = None


class NvidiaRateLimited(Exception):
    """Raised when NVIDIA NIM is still rate-limited/quota-exhausted after
    retries — a signal to the caller to pause and resume later, not to drop
    the item being processed."""


def get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(base_url=config.NVIDIA_BASE_URL, api_key=config.NVIDIA_API_KEY)
    return _client


@retry(times=3, delay=3, backoff=2, exceptions=(APIConnectionError, APITimeoutError, InternalServerError, RateLimitError))
def _create_completion(system_prompt: str, user_prompt: str, temperature: float):
    client = get_client()
    return client.chat.completions.create(
        model=config.NVIDIA_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=temperature,
    )


def chat_json(system_prompt: str, user_prompt: str, temperature: float = 0.3) -> dict | list | None:
    """Call the NVIDIA NIM model and parse its reply as JSON. Returns None on
    failure. Raises NvidiaRateLimited (instead of returning None) when the
    key is still rate-limited/quota-exhausted after retries, so callers can
    pause and preserve progress rather than treating it as "not a grant"."""
    try:
        resp = _create_completion(system_prompt, user_prompt, temperature)
    except RateLimitError as e:
        log.error("NVIDIA NIM still rate-limited after retries: %s", e)
        raise NvidiaRateLimited(str(e)) from e
    except Exception as e:
        log.error("NVIDIA NIM call failed: %s", e)
        return None

    text = resp.choices[0].message.content.strip()
    text = _strip_code_fence(text)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1:
            start = text.find("[")
            end = text.rfind("]")
        if start != -1 and end != -1:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                pass
        log.error("Could not parse JSON from model reply: %r", text[:300])
        return None


def _strip_code_fence(text: str) -> str:
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return text
