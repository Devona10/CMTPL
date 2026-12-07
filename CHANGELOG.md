# Changelog

## 2026-12-07 — Groq integration and final evaluation

### Added and changed

- Configured the OpenAI-compatible Groq endpoint `https://api.groq.com/openai/v1` with model `openai/gpt-oss-20b` through the root `.env`; credentials remain outside source control.
- Added configurable connect/read timeouts, bounded retries for transient transport and retryable HTTP errors, exponential backoff with jitter, and numeric/HTTP-date `Retry-After` handling.
- Replaced the permanent failure cutoff with a recoverable circuit breaker: threshold, cooldown, one half-open probe, close on success, and reopen on failure. Sequential processing remains the default; request pacing defaults to zero.
- Added atomic per-application checkpoints, input/configuration fingerprints, safe resume, and `--retry-fallbacks`. Retry-only runs preserve prior successes, retry only drafts labeled `offline_fallback`, and require a separate destination from the source.
- Completed the 205-application Groq retry run: **205 LLM drafts, zero offline fallbacks**.
- Ran the online evaluator against the 30 labelled examples. It independently generated 30 scoring predictions plus 90 repeated-run predictions (120 total) and wrote the executable report to `output_groq_retry/eval.md`.

### Measured evaluation results

- Needs-review accuracy, precision, recall, and F1: **1.000** each on the 30-example labelled set. This is a small-sample result and must not be interpreted as proven real-world accuracy.
- Repeated-run variation: **19/60 changed comparisons (0.317)**.
- Average drafting time: **2526.917 ms per scoring sample**.
- Tag F1: 3D printing **0.909**; electronics **0.923**; laser cutting **0**; metalwork **0.909**; repair **0.900**; software **1.000**; textiles **1.000**; woodworking **1.000**.
- Groq returned HTTP 429 responses during online evaluation; the client honored `Retry-After` and completed within the bounded retry policy.

## Earlier implementation

- Added validated JSONL ingestion, rejected-record reporting, conservative latest-submission replacement, required pipeline outputs, deterministic rules, offline drafting, structured LLM drafting, and explicitly labeled offline fallbacks.
- Added a Streamlit staff dashboard, SQLite decision history, CSV export, labelled-sample evaluation, and automated tests.
- Added timezone-aware weekly availability checks, calendar-based induction expiry, guardian requirements, and as-of-date handling from `areas.json`.
- Added code validation of model tags, requested-area suggestions, evidence quotes, structured responses, and human-review flags.
- Added project installation, operation, architecture, AI-use, limitation, and change documentation.
