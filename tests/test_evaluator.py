from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.evaluator import evaluate, main
from src.llm_client import LLMError


def _draft(drafted_by: str, summary: str = "A concise summary") -> dict:
    return {
        "drafted_by": drafted_by,
        "tags": ["repair"],
        "summary": summary,
        "needs_review": False,
    }


class EvaluatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.labelled = self.root / "labelled.jsonl"
        self.report_path = self.root / "eval.md"
        sample = {
            "sample_id": "S01",
            "experience": "I repair small appliances.",
            "project_idea": "A monthly repair table.",
            "expected_tags": ["repair"],
            "expected_needs_review": False,
        }
        self.labelled.write_text(json.dumps(sample) + "\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_online_evaluation_accepts_llm_drafts_and_counts_all_calls(self):
        with patch("src.evaluator.draft_application", return_value=_draft("llm")) as draft_mock:
            report = evaluate(self.labelled, self.report_path, offline=False, repeat_runs=2)

        self.assertEqual(draft_mock.call_count, 3)  # one scored draft plus two variation drafts
        self.assertIn("- Actual model-generated predictions: 3", report)
        self.assertIn("- Model-generated predictions used for scoring: 1", report)
        self.assertIn("- Model-generated predictions used for repeated-run variation: 2", report)
        self.assertIn("| repair |", report)
        self.assertIn("## Needs review", report)
        self.assertIn("| Actual no |", report)
        self.assertIn("## Disagreements", report)
        self.assertIn("## Repeated-run variation", report)
        self.assertTrue(self.report_path.exists())

    def test_online_evaluation_rejects_offline_fallback_without_overwriting_report(self):
        previous = "existing report must remain intact\n"
        self.report_path.write_text(previous, encoding="utf-8")
        with patch("src.evaluator.draft_application", return_value=_draft("offline_fallback")):
            with self.assertRaisesRegex(LLMError, "scoring prediction.*offline_fallback"):
                evaluate(self.labelled, self.report_path, offline=False)
        self.assertEqual(self.report_path.read_text(encoding="utf-8"), previous)

    def test_online_evaluation_rejects_offline_draft_without_overwriting_report(self):
        previous = "existing report must remain intact\n"
        self.report_path.write_text(previous, encoding="utf-8")
        with patch("src.evaluator.draft_application", return_value=_draft("offline")):
            with self.assertRaisesRegex(LLMError, "scoring prediction.*offline"):
                evaluate(self.labelled, self.report_path, offline=False)
        self.assertEqual(self.report_path.read_text(encoding="utf-8"), previous)

    def test_online_evaluation_rejects_fallback_during_repeated_run(self):
        previous = "existing report must remain intact\n"
        self.report_path.write_text(previous, encoding="utf-8")
        with patch(
            "src.evaluator.draft_application",
            side_effect=[_draft("llm"), _draft("offline_fallback")],
        ):
            with self.assertRaisesRegex(LLMError, "repeated run 1.*offline_fallback"):
                evaluate(self.labelled, self.report_path, offline=False, repeat_runs=2)
        self.assertEqual(self.report_path.read_text(encoding="utf-8"), previous)

    def test_offline_evaluation_still_writes_metrics(self):
        with patch("src.evaluator.draft_application", return_value=_draft("offline")) as draft_mock:
            report = evaluate(self.labelled, self.report_path, offline=True, repeat_runs=2)

        self.assertEqual(draft_mock.call_count, 3)
        self.assertIn("- Actual model-generated predictions: 0", report)
        self.assertIn("- Model-generated predictions used for scoring: 0", report)
        self.assertIn("- Model-generated predictions used for repeated-run variation: 0", report)
        self.assertIn("## Tag performance", report)
        self.assertIn("## Needs review", report)
        self.assertTrue(self.report_path.exists())

    def test_cli_exposes_repeat_runs(self):
        with patch("sys.argv", ["evaluator", "--repeat-runs", "5"]):
            with patch("src.evaluator.evaluate", return_value="report") as evaluate_mock:
                with contextlib.redirect_stdout(io.StringIO()):
                    main()
        evaluate_mock.assert_called_once_with(
            "data/labelled_sample.jsonl",
            "output/eval.md",
            offline=True,
            repeat_runs=5,
        )


if __name__ == "__main__":
    unittest.main()
