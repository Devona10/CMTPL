"""Minimal OpenAI-compatible Chat Completions client."""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv
except ImportError:  # Offline use has no third-party dependency requirement.
    def load_dotenv(*args: Any, **kwargs: Any) -> None:
        return None

MAX_ATTEMPTS = 5  # tries per draft when the server answers "try again later"
RETRY_STATUSES = {408, 429, 500, 502, 503, 504}
MAX_WAIT_SECONDS = 60
CONNECT_TIMEOUT = 10
READ_TIMEOUT = 120  # a small model on a laptop CPU can take a minute per draft
MAX_FAILURES_IN_A_ROW = 5

# Both are remembered for the rest of the run.
_failures_in_a_row = 0
_plain_payload = False  # True once the endpoint has rejected the optional settings


class LLMError(RuntimeError):
    """A remote model call or response could not be used safely."""


def load_config() -> tuple[str, str, str]:
    """Read the three settings. The key may be empty for a local endpoint."""
    # Anchor .env to the project rather than the process working directory so
    # CLI calls from another directory resolve the same credentials.
    env_file = Path(__file__).resolve().parents[1] / ".env"
    load_dotenv(dotenv_path=env_file, override=False)
    base = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
    model = os.getenv("LLM_MODEL", "").strip()
    key = os.getenv("LLM_API_KEY", "").strip()
    if not base or not model:
        raise LLMError("LLM_BASE_URL and LLM_MODEL must be set to call a model")
    return base, model, key


def chat_completion(messages: list[dict[str, str]]) -> tuple[str, str]:
    """Return (reply text, model name), or raise LLMError.

    After MAX_FAILURES_IN_A_ROW failed requests the endpoint is treated as
    down and is not called again, so a dead endpoint costs seconds, not hours.
    """
    global _failures_in_a_row
    if _failures_in_a_row >= MAX_FAILURES_IN_A_ROW:
        raise LLMError(f"model endpoint skipped after {MAX_FAILURES_IN_A_ROW} failed requests in a row")
    try:
        reply = _request(messages)
    except LLMError as exc:
        _failures_in_a_row += 1
        if _failures_in_a_row == MAX_FAILURES_IN_A_ROW:
            print(f"WARNING: {MAX_FAILURES_IN_A_ROW} model requests failed in a row ({exc}). "
                  "The model will not be called again in this run.", file=sys.stderr, flush=True)
        raise
    _failures_in_a_row = 0
    return reply


def _request(messages: list[dict[str, str]]) -> tuple[str, str]:
    global _plain_payload
    try:
        import requests
    except ImportError as exc:
        raise LLMError("The requests package is required for online mode") from exc
    base, model, key = load_config()
    url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        payload: dict[str, Any] = {"model": model, "messages": messages}
        if not _plain_payload:
            payload["temperature"] = 0
            payload["response_format"] = {"type": "json_object"}
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))
        except requests.RequestException as exc:
            # Unreachable or timed out. Retrying a dead endpoint only wastes time.
            # The class name (ConnectionError, ReadTimeout) is enough for staff;
            # the full message is long and repeats the URL.
            raise LLMError(f"LLM request failed: could not get an answer from the endpoint ({type(exc).__name__})") from exc
        if response.status_code == 400 and not _plain_payload:
            # Some endpoints reject temperature or response_format. Send only
            # the model and the messages from now on.
            _plain_payload = True
            continue
        if response.status_code in RETRY_STATUSES and attempt < MAX_ATTEMPTS:
            time.sleep(_wait_seconds(response.headers.get("Retry-After"), attempt))
            continue
        if response.status_code != 200:
            raise LLMError(f"LLM request failed: HTTP {response.status_code} {response.text[:200]!r}")
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError("LLM response is not a chat completion") from exc
        if not isinstance(content, str) or not content.strip():
            raise LLMError("LLM returned an empty message")
        return content, model
    raise LLMError(f"LLM request failed after {MAX_ATTEMPTS} attempts")


def _wait_seconds(retry_after: str | None, attempt: int) -> float:
    """Pause before the next try: what the server asks for, else 4s, 8s, 16s, 32s."""
    try:
        asked = float(retry_after or 0)
    except ValueError:  # Retry-After may also be a date; fall back to our own wait
        asked = 0.0
    return min(asked if asked > 0 else 2.0 ** (attempt + 1), MAX_WAIT_SECONDS)


def parse_json_object(content: str) -> dict[str, Any]:
    """Return the first JSON object found in a model reply.

    Models often wrap the object in a code fence, write a sentence before it,
    or (reasoning models) start with a <think>...</think> block.
    """
    text = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL)
    decoder = json.JSONDecoder()
    for brace in re.finditer(r"\{", text):
        try:
            parsed, _ = decoder.raw_decode(text, brace.start())
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    raise LLMError("LLM reply contains no JSON object")
