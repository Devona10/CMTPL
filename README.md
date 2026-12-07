# AI drafts, a person decides

A local review tool for the fictional Brasswork Makerspace. Python validates applications and evaluates makerspace rules; an OpenAI-compatible model drafts a briefing note; staff make every applicant decision.

## Verified Groq run

The configured provider is Groq's OpenAI-compatible Chat Completions API:

- Base URL: `https://api.groq.com/openai/v1`
- Model: `openai/gpt-oss-20b`
- Application pipeline: 205 drafts, all 205 marked `drafted_by: "llm"`; no offline fallbacks.
- Online evaluation: 30 labelled examples; 120 model-generated predictions (30 scoring predictions and 90 repeated-run predictions). The generated report is [output_groq_retry/eval.md](output_groq_retry/eval.md).

The evaluation is a small-sample result, not proof of real-world accuracy. In particular, needs-review accuracy of 1.000 on 30 examples must not be interpreted as proven real-world performance. The evaluation run received Groq HTTP 429 responses and completed after honoring `Retry-After` and retrying.

## Architecture

- `src/validator.py`, `deduplicator.py`, and `rule_engine.py`: input checks, conservative repeat-submission handling, and deterministic business rules.
- `src/drafter.py` and `llm_client.py`: constrained AI drafting, JSON validation, offline drafts, and clearly marked online fallbacks.
- `src/pipeline.py`: CLI pipeline, checkpoints, resume, and output generation.
- `src/evaluator.py`: executable labelled-sample metrics and repeated-run variation.
- `src/decision_store.py` and `app/review_app.py`: SQLite decision history, CSV export, and Streamlit staff dashboard.

Rule checks never go to the model. AI drafts are advisory; only staff choose an outcome. See [DESIGN.md](DESIGN.md) for data boundaries and limitations.

## Install

Python 3.11 or newer is required. From the repository root, in PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

`tzdata` supplies the IANA time-zone database on platforms that do not bundle one.

## Configure the model

Copy `.env.example` to `.env` and set:

```dotenv
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-20b
LLM_API_KEY=your_groq_api_key
```

Keep `.env` private and never commit credentials. The client loads this project-root file even when run from another working directory. Reliability settings (timeouts, attempts, retry bounds, breaker threshold/cooldown, and optional pacing) are also listed in `.env.example`. Defaults are 20 seconds to connect, 120 seconds to read, five attempts, and zero inter-request delay.

## Run the application pipeline

Offline mode does not make network calls or require credentials:

```powershell
python -m src.pipeline --input data --output output --offline
```

Online mode uses the configured Groq model:

```powershell
python -m src.pipeline --input data --output output_groq
```

The pipeline writes `rejected.csv`, `superseded.csv`, `rule_checks.csv`, `drafts.jsonl`, plus a private checkpoint manifest. Online drafts that cannot be obtained or validated are labeled `offline_fallback`; they are never counted as LLM drafts. Outputs are processed sequentially. Non-empty output directories are protected from accidental replacement; choose a new output directory or explicitly use `--overwrite` when replacement is intended.

### Resume or retry only fallbacks

Resume a partial run and reuse only successful LLM drafts whose saved input and drafting fingerprints still match:

```powershell
python -m src.pipeline --input data --output output_resumed --resume-from output_partial
```

The completed Groq run can be used to retry only its fallback drafts in a separate destination:

```powershell
python -m src.pipeline --input data --output output_groq_retry --resume-from output_groq --retry-fallbacks
```

This operation preserves successful LLM drafts and requests new drafts only for records marked `offline_fallback`. It does not replace `output_groq`. The destination must be distinct from the source.

## Start the staff dashboard

After generating pipeline outputs, start the local dashboard:

```powershell
streamlit run app/review_app.py
```

Staff can search/filter applications, inspect rule checks and the labeled AI-generated draft, record a decision, view append-only decision history, and export decisions as CSV. The AI never records or selects a staff decision.

## Evaluate drafts

Run deterministic offline evaluation:

```powershell
python -m src.evaluator --input data/labelled_sample.jsonl --output output/eval_offline.md
```

Run the online Groq evaluation (this independently drafts from the 30 labelled examples; it does not score the 205 application drafts):

```powershell
python -m src.evaluator --input data/labelled_sample.jsonl --output output_groq_retry/eval.md --online --repeat-runs 3
```

That command makes one LLM scoring draft and three repeated-run drafts per labelled example: 120 successful model predictions total. Transient retries can add HTTP requests. Evaluation stops without writing a report if a scoring or repeated-run prediction is offline or `offline_fallback`. Metrics, disagreements, timing, and variation are calculated by code; do not edit calculated values by hand. The final supplied report is preserved at `output_groq_retry/eval.md`.

## Tests

```powershell
python -m unittest discover -v
```

The test suite mocks HTTP calls and does not contact Groq.
