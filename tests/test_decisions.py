from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from src.decision_store import export_decisions, history, latest_decisions, record_decision


class DecisionTests(unittest.TestCase):
    def test_history_decline_validation_and_csv_export(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "decisions.sqlite3"
            with self.assertRaises(ValueError): record_decision("A", "Decline", "", db)
            record_decision("A", "Ask for more information", "Please clarify project", db)
            record_decision("A", "Book an induction", "Reviewed details", db)
            self.assertEqual(len(history("A", db)), 2)
            self.assertEqual(latest_decisions(db)[0]["decision"], "Book an induction")
            output = Path(d) / "decisions.csv"
            export_decisions(output, db)
            with output.open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["application_id"], "A")


if __name__ == "__main__":
    unittest.main()
