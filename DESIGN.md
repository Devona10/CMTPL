# Design

## Architecture and data flow

`src.pipeline` reads each JSONL submission independently, validates the required fields, rejects malformed or invalid records, and applies the latest-submission rule. Applicant matching uses exact normalized identity/contact values to avoid merging people with similar names. It writes rejected rows, superseded rows, rule checks, and one draft per current application. Output files are replaced atomically. A private `.pipeline_state.json` manifest records input and drafting-configuration fingerprints for safe resume.

`src.rule_engine` is deterministic Python. `areas.json` is the source of truth for area status, minimum age, guardian threshold, induction type, weekly open slots, and slot timezone. Rules are evaluated as of the date in that file. Open areas receive the required `area_open`, `age`, `induction`, and `availability` rows; closed or unknown areas receive only `area_open`. Missing or unclear values remain unclear and are not filled in by the model.

`src.drafter` creates a concise draft either with the configured OpenAI-compatible Chat Completions endpoint or with deterministic offline heuristics. `src.llm_client` handles timeouts, bounded retries, `Retry-After`, optional request pacing, and a recoverable circuit breaker. Requests run sequentially by default. The dashboard displays drafts and rules separately from SQLite-backed staff decisions.

## Python rules and AI drafting

The model does not validate applications or evaluate business rules. Age boundaries, named guardian checks, 12-calendar-month induction validity, and timezone-aware availability overlap are computed only in Python. A requested time window must overlap an open slot by at least 60 minutes. These checks never grant or deny membership automatically.

For a draft, the model receives only requested area IDs and the applicant's `experience` and `project_idea` fields (each capped at 1,500 characters). These inputs support a summary, tags, evidence, questions, and suggested requested areas. Names, contact information, birth dates, guardian/emergency details, inductions, availability, and application IDs are not sent. Free text is treated as untrusted data. Python validates the JSON structure, allowed tags and areas, and evidence quotes against the original text. Code assigns the application ID and `drafted_by` value.

Offline mode makes no network calls and needs no key. An online request that cannot produce a valid draft gets a deterministic fallback labeled `offline_fallback`; it is not represented as model-generated. That fallback is flagged for human review. A model draft, fallback, rule result, or evaluation score never makes a final applicant decision.

## Human decision authority

The dashboard labels model content as AI-generated draft and shows the original application and individual rule results. A staff member explicitly selects one of: **Book an induction**, **Ask for more information**, or **Decline**. Decline requires a reason. Each staff submission is a new SQLite history entry; the latest entry is displayed while earlier entries remain available. No model or rule outcome automatically selects a decision.

## Retry, checkpoint, and recovery

Connect and read timeouts default to 20 and 120 seconds. Up to five attempts are made by default for transient transport errors and retryable HTTP statuses. Backoff is exponential with jitter and bounded; numeric or HTTP-date `Retry-After` values are honored up to the configured maximum. Authentication and ordinary invalid-model errors are not retried. After the configured consecutive-failure threshold, the circuit opens for a cooldown, permits one half-open probe, then closes on success or reopens on failure. Inter-request delay defaults to zero.

After each completed draft, the pipeline atomically checkpoints the JSONL and fingerprint manifest. `--resume-from` reuses an LLM draft only when the application input and relevant drafting configuration fingerprints match. Offline and fallback drafts are never reused as successful LLM drafts. `--retry-fallbacks` reads a prior output, preserves successful LLM drafts, and selects only `offline_fallback` records for new requests; its destination must be separate from the source. Non-empty destinations are protected unless `--overwrite` is explicit. Older output folders without fingerprints can be checked for matching model, suggested areas, and evidence quotes, but cannot prove that every historical setting was unchanged.

## Evaluation and limitations

The online evaluator independently drafts from `data/labelled_sample.jsonl`; it does not reuse the 205 application drafts because their IDs are not the labelled sample IDs. The saved Groq report uses 30 labelled examples, 30 scoring predictions, and 90 repeated-run predictions. It reports needs-review accuracy/precision/recall/F1 of 1.000 and 19 changed comparisons out of 60 (0.317). Tag F1 ranges from 0 for laser cutting to 1.000 for several tags. These are measured results on this sample only. In particular, needs-review performance on 30 labelled examples must not be interpreted as proven real-world accuracy. Repeated output changes also show that hosted model responses can vary.

The sample is small and synthetic, has no laser-cutting positives or predictions, and cannot establish performance on other applicants, languages, areas, or unusual cases. Tagging can over- or under-include categories, as the disagreements in `output_groq_retry/eval.md` show. Availability uses weekly recurring windows projected around the configured as-of date. The prototype is intended for local use and does not provide staff authentication or multi-user access controls.
