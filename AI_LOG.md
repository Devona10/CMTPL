# AI development log

This project was implemented with OpenAI Codex (GPT-6) as the AI coding assistant. It helped inspect the assignment PDFs, draft the Python modules, dashboard, tests, and documentation, and review execution failures. No applicant data was sent to an external model during implementation. The project itself sends only the limited application fields described in `DESIGN.md` when its online mode is configured.

## Suggestions that were changed after review

1. An initial rule-engine draft created a separate `guardian` result row. The assignment output schema describes four rows for an open area (`area_open`, `age`, `induction`, `availability`). I noticed the mismatch while comparing the code to the PDF and folded named-guardian evaluation into the age result detail, preserving the required row shape.
2. An initial induction-validity draft used a fixed 365-day interval. The data dictionary says “12 months,” which is a calendar period. I changed it to add 12 calendar months (including leap-day clamping) and added a boundary test.
3. The first structured-output validator initialized the allowed suggested-area set as empty, which would have rejected every non-empty suggestion. During code review I caught that the validator needed the source application's requested IDs, passed that set through, and added the subset enforcement.
4. The first dataset pass showed two family members sharing one email address. An email-only match would have merged unrelated people. I changed identity matching to require the exact normalized full name as well as the contact identifier and added a regression test for shared family email.
5. The first timezone boundary test returned `unclear` because the development interpreter lacked an IANA database. I confirmed this was an environment dependency rather than a rule bug, declared `tzdata` in requirements, and included the failure in test reporting before rerunning with the dependency available.

These notes describe development changes and should be updated if further AI-assisted changes are made.
