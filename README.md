# AI drafts, a person decides

A local review tool for the fictional Brasswork Makerspace take-home task. Python validates submissions and checks the stated rules. AI can draft a briefing, while a staff member makes every applicant decision.

## Architecture

- `src/validator.py`, `deduplicator.py`, and `rule_engine.py`: structural checks, conservative repeat-submission handling, and deterministic rules.
- `src/drafter.py` and `llm_client.py`: structured LLM drafting plus a deterministic offline fallback.
- `src/evaluator.py`: executable metrics for the labelled sample.
- `src/decision_store.py`: SQLite history and CSV export.
- `app/review_app.py`: Streamlit staff dashboard.

## Prerequisites and install

Python 3.11 or newer is required. From the repository root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

The `tzdata` dependency supplies the IANA timezone database on platforms that do not include it.

## Environment configuration

Copy `.env.example` to `.env` and set `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY` for your OpenAI-compatible Chat Completions endpoint. The API key may be left blank for a local endpoint without authentication. Never commit `.env`.

The client expects `LLM_BASE_URL` to be either the API root (for example, `http://localhost:11434/v1`) or the full `/chat/completions` URL.

## Run the pipeline

Offline mode requires no endpoint and performs no network calls:

```powershell
python -m src.pipeline --input data --output output --offline
```

Online mode reads the three environment settings and drafts with the configured model:

```powershell
python -m src.pipeline --input data --output output
```

In online mode the pipeline:

- stops at once with exit status 2, writing nothing, if `LLM_BASE_URL` or `LLM_MODEL` is not set;
- prints progress to stderr every 10 drafts, and a summary to stdout that counts drafts by `drafted_by`;
- waits and retries when the endpoint answers "try again later" (HTTP 408, 429 or 5xx), honouring `Retry-After`;
- stops calling the endpoint after 5 failed requests in a row, so an endpoint that is down costs seconds;
- marks any draft the model could not write as `"drafted_by": "offline_fallback"`, flags it for review and gives the reason, then prints a warning with the count.

The output directory receives `rejected.csv`, `superseded.csv`, `rule_checks.csv`, and `drafts.jsonl`. Original input files are read only. The evaluation report `eval.md` is written by the separate evaluation script below, so a pipeline run never overwrites it.

## Start the review dashboard

Run the offline pipeline first so the dashboard has current drafts and checks:

```powershell
streamlit run app/review_app.py
```

Staff can filter applications, review AI drafts and rule checks, record their own decision, inspect history, and export every recorded decision as `decisions.csv`.

## Evaluation and tests

```powershell
python -m src.evaluator            # offline drafts, writes output/eval.md
python -m src.evaluator --online   # drafts with the configured model
python -m src.evaluator --online --repeat-runs 5  # five variation drafts per sample
python -m unittest discover -v
```

Use `--input` and `--output` to evaluate another labelled file or to keep two reports side by side, for example `python -m src.evaluator --online --output output/eval_local.md`. The tests never touch the network.

## Example outputs and limitations

Every required output field follows the assignment PDF. The rule engine evaluates age and induction validity on the `as_of` date in `areas.json` (1 December 2026 in the supplied data, which is also the fallback if the field is missing). An availability window whose end time is earlier than its start, such as 21:00 to 00:00, is read as running past midnight. Unclear dates/zones stay unclear. Repeat applications are matched by exact normalized full name plus email, falling back to phone only when no email is supplied. Offline tag and review drafts are deterministic heuristics; see `DESIGN.md` for scope and limitations.

No LLM credentials were provided during development, so generated checked-in outputs are from offline mode. Configure an endpoint and rerun the online command to produce model drafts.
