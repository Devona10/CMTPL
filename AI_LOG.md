# AI development log

## Assistants and model use

-- **OpenAI Codex (GPT-6)** assisted with code inspection, implementation, debugging, tests, evaluation execution, and the latest documentation update.
- **Claude Opus 5.5** is listed as a co-author in the Git trailers of four earlier commits. This log does not independently specify the exact scope of those contributions.
- **Groq `openai/gpt-oss-20b`** was the application drafting model under evaluation, not a coding assistant. It generated drafts for the configured 205-application pipeline and for the 30-example online evaluation.

The development assistant did not receive the Groq API key. The project sends only requested area IDs, experience, and project idea to the configured model, as described in `DESIGN.md`; the application ID is used locally for correlation and logging.

## Suggestions and issues caught during development

These are concrete corrections made during implementation and verification:

1. **Guardian output shape:** An early rule-engine version proposed a separate guardian result row. Comparing it with the assignment schema showed that an open area must have exactly the four checks `area_open`, `age`, `induction`, and `availability`. Guardian requirements were folded into the age result instead, with the required named-guardian detail preserved.
2. **Induction boundary:** An early calculation treated 12 months as 365 days. The data dictionary specifies calendar months, so the implementation was changed to add 12 calendar months with leap-day clamping and a boundary test.
3. **Repeat-submission identity:** An email-only duplicate match would have merged two family members sharing an email. Matching was changed to require the exact normalized full name and contact identifier, and a regression test was added.
4. **Reliability patch recovery:** During the reliability work, a failed whole-file patch left `src/llm_client.py` deleted. The working-tree status exposed this before testing; the original file was recovered from Git content and the reliability changes were then applied and tested. No generated model output was involved.
5. **Resume test fixture:** A new retry-only test initially used two records with the same identity and contact, so the application's deduplicator correctly collapsed them. The fixture was corrected to use distinct applicants, allowing the test to verify preservation of one successful draft while retrying only the fallback.
6. **Smoke-test discovery:** The standalone Groq smoke-test script attempted imports and exited at module import time, which interfered with `unittest` discovery when dependencies were unavailable in that shell. Imports were moved into its `main()` function, so test discovery no longer executes the smoke test or sends a request.
7. **Evaluation input selection:** It would have been incorrect to score the 205 generated applications as if they were the labelled examples. Inspection showed the labelled IDs are `S01`–`S30` and none match the pipeline application IDs. The evaluator was run in online mode so it independently drafted from the 30 labelled examples; repeated-run checks also rejected non-LLM origins.

## Verified online run

The application pipeline produced 205 drafts from Groq, all labeled `llm`, with zero offline fallbacks. The online evaluation generated 120 predictions: 30 used for scoring and 90 for repeated-run variation. Its measured results are preserved in `output_groq_retry/eval.md`; they are reported as measured and are not manually adjusted. The labelled set has only 30 examples, so its needs-review score is not evidence of proven real-world accuracy.
