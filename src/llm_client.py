"""Minimal OpenAI-compatible Chat Completions client."""
from __future__ import annotations

import json
import os
from typing import Any

try:
    from dotenv import load_dotenv
except ImportError:  # Offline use has no third-party dependency requirement.
    def load_dotenv() -> None:
        return None


class LLMError(RuntimeError):
    """A remote model call or response could not be used safely."""


def chat_completion(messages: list[dict[str, str]], timeout: float = 30.0) -> tuple[str, str]:
    try:
        import requests
    except ImportError as exc:
        raise LLMError("The requests package is required for online mode") from exc
    load_dotenv()
    base = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
    model = os.getenv("LLM_MODEL", "").strip()
    key = os.getenv("LLM_API_KEY", "").strip()
    if not base or not model:
        raise LLMError("LLM_BASE_URL and LLM_MODEL must be configured")
    url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        response = requests.post(url, headers=headers, json={"model": model, "messages": messages, "temperature": 0}, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
        content = payload["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise ValueError("message content is not a string")
        return content, model
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as exc:
        raise LLMError(f"LLM request failed: {exc}") from exc


def parse_json_object(content: str) -> dict[str, Any]:
    """Parse exactly one JSON object, tolerating a single fenced response."""
    text = content.strip()
    if text.startswith("```"):
        text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMError(f"LLM returned malformed JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise LLMError("LLM response must be a JSON object")
    return parsed
