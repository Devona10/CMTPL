# Changelog

## Unreleased

### Fixed

- Availability: a window that runs past midnight (for example 21:00 to 00:00) was skipped, which gave `unclear` instead of `pass` for APP-14580 in the textiles studio. `24:00`, single-digit hours and full day names are now read too.
- Rule checks used a hardcoded 1 December 2026. They now use `as_of` from `areas.json`, and the week used to compare weekly windows is the week containing that date.
- An area listed twice in one application produced two sets of rule rows.
- A cut-off line lost its ID in `rejected.csv`; the ID is now recovered when the line still contains it.
- A `submitted_at` that was null or not text stopped the whole run. Malformed `availability` could do the same.

### Added

- Added validated JSONL ingestion, rejected-record reporting, conservative latest-submission replacement, and required CSV/JSONL output formats.
- Added deterministic rules for area status, age and guardian requirements, 12-month inductions, and timezone-aware availability.
- Added offline drafting and OpenAI-compatible structured LLM drafting with validation and fallback.
- Added labelled-sample evaluation, SQLite staff decision history, CSV export, and Streamlit dashboard.
- Added tests, setup/run documentation, design notes, and AI development log.
