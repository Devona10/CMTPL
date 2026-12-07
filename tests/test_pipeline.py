from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.deduplicator import keep_latest
from src.drafter import draft_application, offline_draft
from src.llm_client import LLMError, parse_json_object
from src.pipeline import read_jsonl, run_pipeline
from src.validator import validate_application


class ValidationTests(unittest.TestCase):
    def test_valid_and_required_fields(self):
        app = {"application_id": "A", "applicant": {"name": "Lee", "email": "lee@x"}, "requested_areas": ["WOOD"]}
        self.assertEqual(validate_application(app), [])
        self.assertIn("missing applicant name", validate_application({**app, "applicant": {"email": "x"}}))
        self.assertTrue(any("contact" in e for e in validate_application({**app, "applicant": {"name": "Lee"}})))
        self.assertTrue(any("requested areas" in e for e in validate_application({**app, "requested_areas": []})))
        self.assertTrue(any("only non-empty area IDs" in e for e in validate_application({**app, "requested_areas": ["WOOD", 12]})))

    def test_malformed_json_rejected_and_line_counted(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.jsonl"
            p.write_text('{"application_id":"A"}\nnot json\n{"application_id":"B","applicant":{"name":"Lee","phone":"1"},"requested_areas":["WOOD"]}\n', encoding="utf-8")
            valid, rejected = read_jsonl(p)
            self.assertEqual([r["_line_number"] for r in valid], [3])
            self.assertEqual(rejected[0]["line_number"], 1)
            self.assertIn("missing applicant name", rejected[0]["reason"])
            self.assertEqual(rejected[1]["line_number"], 2)

    def test_duplicate_application_id_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.jsonl"
            record = {"application_id": "A", "applicant": {"name": "Lee", "email": "lee@example.org"}, "requested_areas": ["WOOD"]}
            p.write_text(json.dumps(record) + "\n" + json.dumps(record) + "\n", encoding="utf-8")
            valid, rejected = read_jsonl(p)
            self.assertEqual(len(valid), 1)
            self.assertEqual(rejected[0]["line_number"], 2)
            self.assertIn("duplicate application_id", rejected[0]["reason"])

    def test_latest_duplicate_is_kept(self):
        records = [
            {"application_id": "OLD", "submitted_at": "2026-01-01T10:00:00+05:30", "applicant": {"name": "Sam Lee", "email": " SAM\u200b@example.org "}, "_line_number": 1},
            {"application_id": "OTHER", "submitted_at": "2026-01-03T10:00:00+05:30", "applicant": {"name": "Sam Lee", "email": "different@example.org"}, "_line_number": 2},
            {"application_id": "NEW", "submitted_at": "2026-01-02T10:00:00+05:30", "applicant": {"name": "Sam Lee", "email": "sam@example.org"}, "_line_number": 3},
        ]
        current, old = keep_latest(records)
        self.assertEqual({r["application_id"] for r in current}, {"NEW", "OTHER"})
        self.assertEqual(old, [{"application_id": "OLD", "replaced_by": "NEW"}])

    def test_shared_family_email_does_not_merge_different_applicants(self):
        records = [
            {"application_id": "CHILD1", "submitted_at": "2026-01-01T10:00:00+05:30", "applicant": {"name": "Kiran Family", "email": "family@example.org"}, "_line_number": 1},
            {"application_id": "CHILD2", "submitted_at": "2026-01-02T10:00:00+05:30", "applicant": {"name": "Divya Family", "email": "family@example.org"}, "_line_number": 2},
        ]
        current, old = keep_latest(records)
        self.assertEqual(len(current), 2)
        self.assertEqual(old, [])

    def test_offline_draft_shape_and_exact_evidence(self):
        app = {"application_id": "A", "experience": "I solder small kits.", "project_idea": "An LED lamp.", "requested_areas": ["ELEC"], "applicant": {}, "availability": {}}
        draft = offline_draft(app)
        self.assertEqual(draft["drafted_by"], "offline")
        self.assertEqual(draft["tags"], ["electronics"])
        self.assertTrue(all(e["quote"] in app[e["field"]] for e in draft["evidence"]))
        self.assertEqual(set(draft), {"application_id", "tags", "summary", "suggested_areas", "evidence", "questions_for_staff", "needs_review", "review_reasons", "drafted_by", "model"})

    def test_llm_malformed_json_and_api_failure_fallback(self):
        with self.assertRaises(LLMError):
            parse_json_object("not json")
        app = {"application_id": "A", "experience": "I solder small kits.", "project_idea": "LED lamp", "requested_areas": ["ELEC"], "applicant": {}, "availability": {}}
        with patch("src.drafter.chat_completion", side_effect=LLMError("timeout")):
            draft = draft_application(app, offline=False)
        # A draft the model failed to write must not look like a plain offline run.
        self.assertEqual(draft["drafted_by"], "offline_fallback")
        self.assertTrue(draft["needs_review"])
        self.assertTrue(any("timeout" in s for s in draft["review_reasons"]))

    def test_complete_offline_pipeline_outputs_valid_jsonl(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as d:
            stats = run_pipeline(root / "data", d, offline=True)
            out = Path(d)
            self.assertEqual(stats["drafts"], stats["current"])
            self.assertEqual(stats["as_of"], "2026-12-01")
            self.assertEqual(stats["drafted_by"], {"offline": stats["drafts"]})
            for name in ("rejected.csv", "superseded.csv", "rule_checks.csv", "drafts.jsonl"):
                self.assertTrue((out / name).exists())
            drafts = [json.loads(line) for line in (out / "drafts.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(drafts), stats["current"])
            self.assertTrue(all(d["drafted_by"] == "offline" for d in drafts))
            with (out / "rule_checks.csv").open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertTrue(all(r["result"] in {"pass", "fail", "unclear"} for r in rows))

    def test_cut_off_line_keeps_its_application_id(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.jsonl"
            p.write_text('{"application_id": "APP-1", "applicant": {"name": "Lee", "windows": [{\n', encoding="utf-8")
            valid, rejected = read_jsonl(p)
            self.assertEqual(valid, [])
            self.assertEqual(rejected[0]["application_id"], "APP-1")
            self.assertIn("malformed JSON", rejected[0]["reason"])

    def test_unreadable_submitted_at_does_not_stop_the_run(self):
        records = [
            {"application_id": "DATED", "submitted_at": "2026-01-01T10:00:00+05:30", "applicant": {"name": "Sam Lee", "email": "sam@example.org"}, "_line_number": 1},
            {"application_id": "NULL", "submitted_at": None, "applicant": {"name": "Sam Lee", "email": "sam@example.org"}, "_line_number": 2},
            {"application_id": "NUMBER", "submitted_at": 20260101, "applicant": {"name": "Sam Lee", "email": "sam@example.org"}, "_line_number": 3},
        ]
        current, old = keep_latest(records)
        self.assertEqual([r["application_id"] for r in current], ["DATED"])
        self.assertEqual({r["application_id"] for r in old}, {"NULL", "NUMBER"})

    def test_online_run_without_an_endpoint_stops_before_writing(self):
        with tempfile.TemporaryDirectory() as d, patch.dict("os.environ", {"LLM_BASE_URL": "", "LLM_MODEL": ""}):
            out = Path(d) / "out"
            with self.assertRaises(LLMError):
                run_pipeline(Path(__file__).resolve().parents[1] / "data", out, offline=False)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
