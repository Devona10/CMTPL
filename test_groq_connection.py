"""One-request Groq Chat Completions smoke test (does not run the pipeline)."""
from __future__ import annotations
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


EXPECTED_BASE_URL = "https://api.groq.com/openai/v1"
EXPECTED_MODEL = "openai/gpt-oss-20b"
CONNECT_TIMEOUT_SECONDS = 10
READ_TIMEOUT_SECONDS = 60


def _safe_error_message(response: requests.Response) -> str:
    """Classify an API error without echoing response bodies or credentials."""
    if response.status_code in (401, 403):
        return "Groq authentication failed. Check that LLM_API_KEY is valid and has access to the API."
    if response.status_code == 429:
        return "Groq rate limit reached. Wait and try the one-request check again later."
    if response.status_code in (400, 404):
        try:
            error = response.json().get("error", {})
            text = " ".join(str(error.get(key, "")) for key in ("code", "type", "message")).casefold()
        except (ValueError, AttributeError, TypeError):
            text = ""
        if "model" in text and any(
            phrase in text
            for phrase in (
                "not found", "invalid", "unsupported", "not supported", "does not exist",
                "doesn't exist", "unknown model", "decommission",
            )
        ):
            return "Groq rejected the model ID. Confirm LLM_MODEL is a model currently available to your account."
        return f"Groq rejected the request (HTTP {response.status_code}). Check the model ID and JSON-mode support."
    if response.status_code >= 500:
        return f"Groq service returned HTTP {response.status_code}. Try again later."
    return f"Groq request failed with HTTP {response.status_code}."


def main() -> int:
    try:
        import requests
        from dotenv import load_dotenv
        from src.llm_client import LLMError, load_config, parse_json_object
    except ImportError as exc:
        print(f"Cannot run Groq check: missing dependency ({type(exc).__name__}). Install requirements.txt.")
        return 2
    try:
        # Use the same project-root .env loading path as the application client.
        root_env = Path(__file__).resolve().parent / ".env"
        load_dotenv(dotenv_path=root_env, override=False)
        base_url, model, api_key = load_config()
    except LLMError as exc:
        print(f"Configuration error: {exc}")
        return 2
    except Exception as exc:
        print(f"Configuration error: could not load the project .env ({type(exc).__name__}).")
        return 2

    if base_url != EXPECTED_BASE_URL:
        print("Configuration error: LLM_BASE_URL is not the requested Groq OpenAI-compatible base URL.")
        return 2
    if model != EXPECTED_MODEL:
        print("Configuration error: LLM_MODEL does not match the requested Groq model ID.")
        return 2
    if not api_key:
        print("Configuration error: LLM_API_KEY is missing from the environment and project .env.")
        return 2

    url = f"{base_url}/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": "Return only a valid JSON object with exactly two keys: message (a short string) and status (the string ok)."},
            {"role": "user", "content": "Confirm this one-request connection test."},
        ],
        "response_format": {"type": "json_object"},
    }

    print("Configuration loaded from the project root .env, independent of the current directory.")
    print("Provider: Groq; requested model configured; API key present (value hidden).")
    print("Sending exactly one Chat Completions request...")
    try:
        # Intentionally one direct POST: no retries or fallback can produce extra requests.
        response = requests.post(url, headers=headers, json=body, timeout=(CONNECT_TIMEOUT_SECONDS, READ_TIMEOUT_SECONDS))
    except requests.Timeout:
        print("Connection failed: Groq did not answer before the timeout.")
        return 1
    except requests.ConnectionError:
        print("Connection failed: could not connect to the Groq API host.")
        return 1
    except requests.RequestException as exc:
        print(f"Connection failed: {type(exc).__name__}.")
        return 1

    if response.status_code != 200:
        print(_safe_error_message(response))
        return 1

    try:
        content = response.json()["choices"][0]["message"]["content"]
        parsed = parse_json_object(content)
    except (ValueError, KeyError, IndexError, TypeError, LLMError) as exc:
        print(f"Response received, but could not parse the expected Chat Completions JSON ({type(exc).__name__}).")
        return 1

    if not isinstance(parsed.get("message"), str) or parsed.get("status") != "ok":
        print("Response JSON was parsed, but it did not contain the expected message and status fields.")
        return 1

    print("Connection successful: received and parsed the model's JSON response.")
    print(json.dumps({"message": parsed["message"], "status": parsed["status"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
