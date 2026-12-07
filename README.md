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

Online mode reads environment settings and drafts with the configured model; any unusable model response falls back to a marked offline draft:

```powershell
python -m src.pipeline --input data --output output
```

The output directory receives `rejected.csv`, `superseded.csv`, `rule_checks.csv`, `drafts.jsonl`, and `eval.md`. Original input files are read only.

## Start the review dashboard

Run the offline pipeline first so the dashboard has current drafts and checks:

```powershell
streamlit run app/review_app.py
```

Staff can filter applications, review AI drafts and rule checks, record their own decision, inspect history, and export every recorded decision as `decisions.csv`.

## Evaluation and tests

```powershell
python -m src.evaluator
python -m unittest discover -v
```

To run the evaluation module directly with its defaults, use `python -c "from src.evaluator import evaluate; evaluate('data/labelled_sample.jsonl', 'output/eval.md', offline=True)"`.

## Example outputs and limitations

Every required output field follows the assignment PDF. The rule engine evaluates age and induction validity on the `as_of` date in `areas.json` (1 December 2026 in the supplied data, which is also the fallback if the field is missing). An availability window whose end time is earlier than its start, such as 21:00 to 00:00, is read as running past midnight. Unclear dates/zones stay unclear. Repeat applications are matched by exact normalized full name plus email, falling back to phone only when no email is supplied. Offline tag and review drafts are deterministic heuristics; see `DESIGN.md` for scope and limitations.

No LLM credentials were provided during development, so generated checked-in outputs are from offline mode. Configure an endpoint and rerun the online command to produce model drafts.
