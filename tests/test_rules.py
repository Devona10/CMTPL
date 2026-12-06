from __future__ import annotations

import unittest
from datetime import date

from src.rule_engine import age_on, availability_result, check_area, induction_result


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.wood = {"area_id": "WOOD", "status": "open", "min_age": 16, "guardian_below": 18, "induction": "IND-WOOD", "open_slots": [["Sat", "10:00", "16:00"]]}

    def test_age_boundary_and_leap_day(self):
        self.assertEqual(age_on("2010-12-01"), 16)
        self.assertEqual(age_on("2010-12-02"), 15)
        self.assertEqual(age_on("bad"), None)

    def test_area_minimum_age_boundary(self):
        app = {"application_id": "A", "applicant": {"date_of_birth": "2010-12-01"}, "guardian": {"name": "Guardian"}, "inductions": [], "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "10:00", "to": "11:00"}]}}
        age_row = next(r for r in check_area(app, "WOOD", {"WOOD": self.wood}, "Asia/Kolkata") if r["check"] == "age")
        self.assertEqual(age_row["result"], "pass")
        app["applicant"]["date_of_birth"] = "2011-12-01"
        age_row = next(r for r in check_area(app, "WOOD", {"WOOD": self.wood}, "Asia/Kolkata") if r["check"] == "age")
        self.assertEqual(age_row["result"], "fail")

    def test_conflicting_stated_age_is_unclear(self):
        app = {"application_id": "A", "applicant": {"date_of_birth": "2011-04-07", "stated_age": 19}, "guardian": None, "inductions": [], "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "10:00", "to": "11:00"}]}}
        age_row = next(r for r in check_area(app, "WOOD", {"WOOD": self.wood}, "Asia/Kolkata") if r["check"] == "age")
        self.assertEqual(age_row["result"], "unclear")
        self.assertIn("staff confirmation", age_row["detail"])

    def test_guardian_requirement_named(self):
        base = {"application_id": "A", "applicant": {"date_of_birth": "2010-06-01"}, "requested_areas": ["WOOD"], "inductions": [], "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "10:00", "to": "11:00"}]}}
        row = next(r for r in check_area(base, "WOOD", {"WOOD": self.wood}, "Asia/Kolkata") if r["check"] == "age")
        self.assertEqual(row["result"], "fail")
        base["guardian"] = {"name": "A. Guardian"}
        row = next(r for r in check_area(base, "WOOD", {"WOOD": self.wood}, "Asia/Kolkata") if r["check"] == "age")
        self.assertEqual(row["result"], "pass")

    def test_induction_12_month_calendar_boundary(self):
        self.assertEqual(induction_result({"inductions": [{"induction": "IND-WOOD", "completed_on": "2025-12-01"}]}, "IND-WOOD")[0], "pass")
        self.assertEqual(induction_result({"inductions": [{"induction": "IND-WOOD", "completed_on": "2025-11-30"}]}, "IND-WOOD")[0], "fail")
        self.assertEqual(induction_result({"inductions": [{"induction": "IND-WOOD", "completed_on": "not-a-date"}]}, "IND-WOOD")[0], "unclear")

    def test_timezone_and_exact_60_minutes(self):
        app = {"availability": {"timezone": "Europe/London", "windows": [{"day": "Sat", "from": "04:30", "to": "05:30"}]}}
        status, _ = availability_result(app, self.wood, "Asia/Kolkata")
        self.assertEqual(status, "pass")
        app["availability"]["windows"][0] = {"day": "Sat", "from": "04:30", "to": "05:29"}
        status, _ = availability_result(app, self.wood, "Asia/Kolkata")
        self.assertEqual(status, "fail")

    def test_unknown_closed_and_missing_timezone(self):
        app = {"application_id": "A", "applicant": {"date_of_birth": "1990-01-01"}, "inductions": [], "availability": {}}
        self.assertEqual([r["check"] for r in check_area(app, "NOPE", {"WOOD": self.wood}, "Asia/Kolkata")], ["area_open"])
        closed = {**self.wood, "status": "closed"}
        self.assertEqual([r["check"] for r in check_area(app, "WOOD", {"WOOD": closed}, "Asia/Kolkata")], ["area_open"])
        self.assertEqual(availability_result(app, self.wood, "Asia/Kolkata")[0], "unclear")


if __name__ == "__main__":
    unittest.main()
