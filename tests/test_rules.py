from __future__ import annotations

import unittest
from datetime import date

from src.rule_engine import DEFAULT_AS_OF, age_on, as_of_date, availability_result, check_area, evaluate_application, induction_result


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

    def test_window_that_runs_past_midnight(self):
        # 21:00-00:00 in Singapore is 18:30-21:30 in India, inside this slot.
        textiles = {**self.wood, "open_slots": [["Wed", "18:00", "21:00"]]}
        app = {"availability": {"timezone": "Asia/Singapore", "windows": [{"day": "Wed", "from": "21:00", "to": "00:00"}]}}
        self.assertEqual(availability_result(app, textiles, "Asia/Kolkata")[0], "pass")
        app["availability"]["windows"][0]["to"] = "24:00"
        self.assertEqual(availability_result(app, textiles, "Asia/Kolkata")[0], "pass")
        # 23:30 to 00:20 is only 50 minutes, so it cannot give a 60-minute overlap.
        late = {**self.wood, "open_slots": [["Wed", "22:00", "23:59"], ["Thu", "00:00", "02:00"]]}
        app = {"availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Wed", "from": "23:30", "to": "00:20"}]}}
        self.assertEqual(availability_result(app, late, "Asia/Kolkata")[0], "fail")
        # The same start and end time is either nothing or a whole day: unclear.
        app["availability"]["windows"][0] = {"day": "Wed", "from": "10:00", "to": "10:00"}
        self.assertEqual(availability_result(app, late, "Asia/Kolkata")[0], "unclear")

    def test_window_that_lands_in_the_next_week(self):
        # Sunday 20:00-23:00 in New York is Monday 06:30-09:30 in India.
        monday_slot = {**self.wood, "open_slots": [["Mon", "07:00", "09:00"]]}
        app = {"availability": {"timezone": "America/New_York", "windows": [{"day": "Sun", "from": "20:00", "to": "23:00"}]}}
        self.assertEqual(availability_result(app, monday_slot, "Asia/Kolkata")[0], "pass")

    def test_malformed_availability_is_unclear_not_a_crash(self):
        for broken in ("weekday evenings", ["Sat"], 7, None):
            self.assertEqual(availability_result({"availability": broken}, self.wood, "Asia/Kolkata")[0], "unclear")
        app = {"availability": {"timezone": "Asia/Kolkata", "windows": [{"day": None, "from": 9, "to": []}, "Sat morning"]}}
        self.assertEqual(availability_result(app, self.wood, "Asia/Kolkata")[0], "unclear")

    def test_as_of_comes_from_areas_json(self):
        self.assertEqual(as_of_date({"as_of": "2027-03-15"}), date(2027, 3, 15))
        for missing in ({}, {"as_of": None}, {"as_of": "soon"}):
            self.assertEqual(as_of_date(missing), DEFAULT_AS_OF)
        app = {"application_id": "A", "applicant": {"date_of_birth": "2010-12-01"}, "guardian": {"name": "Guardian"}, "requested_areas": ["WOOD"],
               "inductions": [{"induction": "IND-WOOD", "completed_on": "2025-12-01"}],
               "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "10:00", "to": "11:00"}]}}
        results = lambda as_of: {r["check"]: r["result"] for r in evaluate_application(app, {"as_of": as_of, "slot_timezone": "Asia/Kolkata", "areas": [self.wood]})}
        # The day before the 16th birthday: too young. A year later: old enough, but the induction has run out.
        self.assertEqual(results("2026-11-30")["age"], "fail")
        self.assertEqual(results("2026-12-01"), {"area_open": "pass", "age": "pass", "induction": "pass", "availability": "pass"})
        self.assertEqual(results("2027-12-01")["induction"], "fail")

    def test_area_requested_twice_gets_one_set_of_rows(self):
        app = {"application_id": "A", "applicant": {"date_of_birth": "1990-01-01"}, "requested_areas": ["WOOD", "WOOD"], "inductions": [],
               "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "10:00", "to": "11:00"}]}}
        rows = evaluate_application(app, {"as_of": "2026-12-01", "slot_timezone": "Asia/Kolkata", "areas": [self.wood]})
        self.assertEqual([r["check"] for r in rows], ["area_open", "age", "induction", "availability"])


if __name__ == "__main__":
    unittest.main()
