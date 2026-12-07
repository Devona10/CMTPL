"""OpenAI-compatible Chat Completions client with bounded retry and recovery."""
from __future__ import annotations

import email.utils
import json
import logging
import os
import random
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv(*args: Any, **kwargs: Any) -> None:
        return None

logger = logging.getLogger(__name__)
RETRY_STATUSES = {408, 429, 500, 502, 503, 504}
MAX_ATTEMPTS = 5
CONNECT_TIMEOUT = 20
READ_TIMEOUT = 120
RETRY_BASE_SECONDS = 1.0
MAX_WAIT_SECONDS = 30.0
MAX_RETRY_AFTER_SECONDS = 300.0
MAX_FAILURES_IN_A_ROW = 5
CIRCUIT_COOLDOWN_SECONDS = 30.0
_failures_in_a_row = 0  # retained for compatibility with existing diagnostics/tests
_plain_payload = False


class LLMError(RuntimeError):
    """A remote model call or response could not be used safely."""


def _env_float(name: str, default: float, minimum: float = 0.0) -> float:
    try:
        return max(minimum, float(os.getenv(name, default)))
    except (TypeError, ValueError):
        return default


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    try:
        return max(minimum, int(os.getenv(name, default)))
    except (TypeError, ValueError):
        return default


def load_config() -> tuple[str, str, str]:
    env_file = Path(__file__).resolve().parents[1] / ".env"
    load_dotenv(dotenv_path=env_file, override=False)
    base = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
    model = os.getenv("LLM_MODEL", "").strip()
    key = os.getenv("LLM_API_KEY", "").strip()
    if not base or not model:
        raise LLMError("LLM_BASE_URL and LLM_MODEL must be set to call a model")
    return base, model, key


class _CircuitBreaker:
    """Thread-safe closed/open/half-open breaker with one probe at a time."""
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.state = "closed"
        self.failures = 0
        self.opened_at = 0.0
        self.probe_active = False

    def acquire(self) -> str:
        with self.lock:
            now = time.monotonic()
            if self.state == "open":
                if now - self.opened_at < _env_float("LLM_CIRCUIT_COOLDOWN_SECONDS", CIRCUIT_COOLDOWN_SECONDS):
                    raise LLMError("model endpoint circuit is open during cooldown")
                self.state = "half_open"
            if self.state == "half_open":
                if self.probe_active:
                    raise LLMError("model endpoint circuit is half-open; probe already in progress")
                self.probe_active = True
            return self.state

    def success(self) -> None:
        with self.lock:
            self.state, self.failures, self.probe_active = "closed", 0, False

    def failure(self) -> None:
        with self.lock:
            self.probe_active = False
            if self.state == "half_open":
                self.state, self.opened_at = "open", time.monotonic()
                logger.warning("LLM circuit breaker state=open after failed half-open probe")
                return
            self.failures += 1
            if self.failures >= _env_int("LLM_CIRCUIT_FAILURE_THRESHOLD", MAX_FAILURES_IN_A_ROW):
                self.state, self.opened_at = "open", time.monotonic()
                logger.warning("LLM circuit breaker state=open after %d consecutive failures", self.failures)


_breaker = _CircuitBreaker()
_pace_lock = threading.Lock()
_last_request_at = 0.0


def _pace_request() -> None:
    global _last_request_at
    delay = _env_float("LLM_INTER_REQUEST_DELAY_SECONDS", 0.0)
    if not delay:
        return
    with _pace_lock:
        now = time.monotonic()
        wait = max(0.0, _last_request_at + delay - now)
        if wait:
            time.sleep(wait)
        _last_request_at = time.monotonic()


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        seconds = float(value.strip())
        return max(0.0, seconds)
    except ValueError:
        try:
            when = email.utils.parsedate_to_datetime(value)
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


def _wait_seconds(retry_after: str | None, attempt: int) -> float:
    asked = _retry_after_seconds(retry_after)
    if asked is not None:
        # Never retry earlier than the server requested. If it exceeds our
        # configured bound, the caller treats it as non-retryable for this run.
        return asked
    ceiling = min(_env_float("LLM_RETRY_MAX_SECONDS", MAX_WAIT_SECONDS),
                  _env_float("LLM_RETRY_BASE_SECONDS", RETRY_BASE_SECONDS) * (2 ** max(0, attempt - 1)))
    return random.uniform(0.0, max(0.0, ceiling))


def chat_completion(messages: list[dict[str, str]], application_id: str = "") -> tuple[str, str]:
    global _failures_in_a_row
    state = _breaker.acquire()
    logger.info("LLM request application_id=%s circuit=%s", application_id or "unknown", state)
    try:
        result = _request(messages, application_id, single_attempt=(state == "half_open"))
    except LLMError:
        _failures_in_a_row += 1
        _breaker.failure()
        raise
    _failures_in_a_row = 0
    _breaker.success()
    return result


def _request(messages: list[dict[str, str]], application_id: str = "", single_attempt: bool = False) -> tuple[str, str]:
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
    attempts = 1 if single_attempt else _env_int("LLM_MAX_ATTEMPTS", MAX_ATTEMPTS)
    timeout = (_env_float("LLM_CONNECT_TIMEOUT_SECONDS", CONNECT_TIMEOUT, 0.1),
               _env_float("LLM_READ_TIMEOUT_SECONDS", READ_TIMEOUT, 0.1))
    transient = (requests.ConnectTimeout, requests.ReadTimeout, requests.ConnectionError)
    last_error = "request failed"
    for attempt in range(1, attempts + 1):
        payload: dict[str, Any] = {"model": model, "messages": messages}
        if not _plain_payload:
            payload.update(temperature=0, response_format={"type": "json_object"})
        try:
            _pace_request()
            response = requests.post(url, headers=headers, json=payload, timeout=timeout)
        except transient as exc:
            last_error = type(exc).__name__
            if attempt >= attempts:
                break
            delay = _wait_seconds(None, attempt)
            logger.warning("LLM retry application_id=%s attempt=%d/%d reason=%s delay=%.2fs", application_id or "unknown", attempt, attempts, last_error, delay)
            time.sleep(delay)
            continue
        except requests.RequestException as exc:
            raise LLMError(f"LLM request failed: {type(exc).__name__}") from exc
        if response.status_code == 400 and not _plain_payload:
            body = str(getattr(response, "text", "")).lower()
            if "temperature" in body or "response_format" in body or "json_object" in body:
                _plain_payload = True
                continue
        if response.status_code in RETRY_STATUSES and attempt < attempts:
            asked = _retry_after_seconds(response.headers.get("Retry-After"))
            if asked is not None and asked > _env_float("LLM_MAX_RETRY_AFTER_SECONDS", MAX_RETRY_AFTER_SECONDS):
                raise LLMError(f"LLM request failed: HTTP {response.status_code}; Retry-After exceeds configured maximum")
            delay = asked if asked is not None else _wait_seconds(None, attempt)
            logger.warning("LLM retry application_id=%s attempt=%d/%d reason=HTTP_%d delay=%.2fs", application_id or "unknown", attempt, attempts, response.status_code, delay)
            time.sleep(delay)
            continue
        if response.status_code != 200:
            # Do not include response body, which may contain echoed request data.
            raise LLMError(f"LLM request failed: HTTP {response.status_code}")
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError("LLM response is not a chat completion") from exc
        if not isinstance(content, str) or not content.strip():
            raise LLMError("LLM returned an empty message")
        return content, model
    raise LLMError(f"LLM request failed after {attempts} attempts ({last_error})")


def parse_json_object(content: str) -> dict[str, Any]:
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
