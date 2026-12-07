# Changelog

## Unreleased

### Fixed

- Availability: a window that runs past midnight (for example 21:00 to 00:00) was skipped, which gave `unclear` instead of `pass` for APP-14580 in the textiles studio. `24:00`, single-digit hours and full day names are now read too.
- Rule checks used a hardcoded 1 December 2026. They now use `as_of` from `areas.json`, and the week used to compare weekly windows is the week containing that date.
- An area listed twice in one application produced two sets of rule rows.
- A cut-off line lost its ID in `rejected.csv`; the ID is now recovered when the line still contains it.
- A `submitted_at` that was null or not text stopped the whole run. Malformed `availability` could do the same.
- Online mode with no endpoint configured wrote 205 offline drafts and exited 0 without a warning. It now exits with status 2 before writing anything.

### Changed

- Model replies are repaired instead of rejected: text around the JSON, an extra key, a tag outside the list, an area that was not requested or a quote that is not in the application no longer discards the whole draft.
- A draft the model could not write is marked `"drafted_by": "offline_fallback"` and not `"offline"`.
- Reasons for review found by code are added to model drafts as well as offline ones.
- The model is sent the requested areas and the two free-text fields, each cut to 1,500 characters. The application ID is no longer sent.
- The client retries HTTP 408, 429 and 5xx with a wait, honours `Retry-After`, drops `temperature` and JSON mode if the endpoint rejects them, and stops calling an endpoint after 5 failed requests in a row.
- Online runs print progress to stderr, and the summary counts drafts by `drafted_by` and shows the `as_of` date.
- The pipeline no longer writes `eval.md`; only `python -m src.evaluator` does. An online pipeline run now makes one request per application.
- Offline evidence quotes are capped at 200 characters; one draft line was 50 KB.

### Added

- Added validated JSONL ingestion, rejected-record reporting, conservative latest-submission replacement, and required CSV/JSONL output formats.
- Added deterministic rules for area status, age and guardian requirements, 12-month inductions, and timezone-aware availability.
- Added offline drafting and OpenAI-compatible structured LLM drafting with validation and fallback.
- Added labelled-sample evaluation, SQLite staff decision history, CSV export, and Streamlit dashboard.
- Added tests, setup/run documentation, design notes, and AI development log.
