# Design

## Implementation plan

1. Read the assignment PDFs and inspect the supplied JSONL/JSON inputs.
2. Build the offline ingestion, identity matching, validation, and rule checks.
3. Add deterministic drafts, optional LLM drafting, and executable evaluation.
4. Add the staff dashboard, append-only SQLite decision history, and export.
5. Run tests and the complete offline pipeline, then smoke-test the dashboard.

## How the system works

`src.pipeline` reads each JSONL line independently, validates the required identity/contact/request fields, and sends unusable lines to `rejected.csv`. It groups repeat submissions by exact normalized full name plus exact normalized email (or phone when email is absent), keeps the latest timestamp, and records replaced records in `superseded.csv`. Rule checks use only `areas.json` and Python. Ages and inductions are judged on the `as_of` date in `areas.json` (1 December 2026 in the supplied data), so another data set with another date needs no code change. An open area receives `area_open`, `age`, `induction`, and `availability` checks; closed or unknown areas receive only `area_open`. Missing information and unrecognized zones remain `unclear` where the relevant check cannot be performed. Age is calculated from `date_of_birth`; if an optional `stated_age` disagrees, the age check is `unclear` for staff confirmation. Guardian requirements are included in the age check detail/result to preserve the assignment's four-row rule schema.

The draft step uses an OpenAI-compatible Chat Completions endpoint when online mode is selected. `--offline` bypasses the client and all network code, producing a deterministic keyword-based draft. Both paths write the same JSON keys. Invalid LLM output falls back to an offline draft and flags human review. `app/review_app.py` reads pipeline outputs and stores each staff submission as a separate SQLite row. The latest choice is shown in the dashboard, and prior choices remain in history. The evaluation script computes tag and review-flag metrics from the 30 labelled examples.

## Information sent to the model

Only `application_id`, the applicant's requested area IDs, `experience`, and `project_idea` are sent. The application ID lets the draft be joined back to its record; requested areas bound area suggestions; the two free-text fields support concise summaries, tags, evidence quotes, and questions. Contact details, date of birth, guardian details, emergency contact, availability, and induction history are not sent because the model does not validate rules or decide outcomes. Free text is explicitly treated as untrusted source data. Evidence is accepted only when its quote is an exact substring of the source experience or project idea, and suggested areas must be requested area IDs.

## What remains with staff

Staff read the original record, rule results, and clearly labelled AI-generated draft. Only staff can choose “Book an induction”, “Ask for more information”, or “Decline”. A decline requires a reason. Rule failures, the model's review flag, and model suggestions do not approve or reject anyone. Decision history is append-only.

## Limitations and unsupported cases

Identity matching intentionally avoids fuzzy name similarity and combines an exact normalized full name with an exact email, falling back to a normalized phone only when email is absent. Shared contact details under different names remain separate. A person changing both name spelling and contact may not match; staff should review this operational risk. Weekly availability is compared using recurring local weekday/time windows and IANA zones. Ambiguous/invalid time zones and unusable windows are unclear. A window whose end is earlier than its start is read as running past midnight; one with the same start and end is unclear. Weekly windows have no date, so they are compared in the week containing `as_of`; a zone that changes its clocks later in the year can give a different answer then. The offline tagger is a transparent keyword baseline, not a language model; negation and nuanced context can be missed. The labelled sample has only 30 short examples. No LLM endpoint is configured by default, and endpoint-specific JSON-mode behavior is not assumed. The prototype has no staff authentication or multi-user access controls and is intended for local use only.
