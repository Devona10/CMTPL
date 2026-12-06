"""Deterministic eligibility checks. These checks never make a final decision."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

AS_OF = date(2026, 12, 1)
WEEKDAYS = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}


def age_on(dob: str, as_of: date = AS_OF) -> int | None:
    try:
        birth = date.fromisoformat(dob)
    except (TypeError, ValueError):
        return None
    return as_of.year - birth.year - ((as_of.month, as_of.day) < (birth.month, birth.day))


def stated_age_conflicts(stated_age: Any, calculated_age: int | None) -> bool:
    """Flag an unusable or inconsistent optional stated_age when DOB is valid."""
    if stated_age is None or calculated_age is None:
        return False
    if isinstance(stated_age, int) and not isinstance(stated_age, bool):
        normalized = stated_age
    elif isinstance(stated_age, str) and stated_age.strip().isdecimal():
        normalized = int(stated_age.strip())
    else:
        return True
    return normalized != calculated_age


def induction_result(application: dict[str, Any], induction_code: str, as_of: date = AS_OF) -> tuple[str, str]:
    found = []
    matching = []
    uncertain = False
    inductions = application.get("inductions")
    if inductions is not None and not isinstance(inductions, list):
        return "unclear", "Existing induction records could not be interpreted"
    for item in inductions or []:
        if not isinstance(item, dict):
            continue
        if item.get("induction") != induction_code:
            continue
        matching.append(item)
        try:
            completed = date.fromisoformat(item.get("completed_on", ""))
        except (TypeError, ValueError):
            uncertain = True
            continue
        if completed > as_of:
            uncertain = True
            continue
        # Add 12 calendar months (clamping leap day to the last valid day).
        month_index = completed.year * 12 + completed.month - 1 + 12
        expiry_year, expiry_month0 = divmod(month_index, 12)
        expiry_month = expiry_month0 + 1
        try:
            expires = date(expiry_year, expiry_month, completed.day)
        except ValueError:
            expires = date(expiry_year, expiry_month + 1, 1) - timedelta(days=1) if expiry_month < 12 else date(expiry_year + 1, 1, 1) - timedelta(days=1)
        if completed <= as_of <= expires:
            found.append(completed)
    if found:
        return "pass", f"Valid {induction_code} induction completed {max(found).isoformat()}"
    if uncertain:
        return "unclear", f"A matching {induction_code} record has an invalid or future completion date"
    if not matching and any(not isinstance(item, dict) for item in (inductions or [])):
        return "unclear", "Existing induction records could not be interpreted"
    return "fail", f"No valid {induction_code} induction on record as of {as_of.isoformat()}"


def availability_result(application: dict[str, Any], area_data: dict[str, Any], slot_timezone: str) -> tuple[str, str]:
    availability = application.get("availability") or {}
    applicant_tz = availability.get("timezone")
    windows = availability.get("windows")
    if not isinstance(applicant_tz, str) or not applicant_tz or not isinstance(windows, list):
        return "unclear", "Availability timezone or windows are missing/unclear"
    try:
        source_zone, slot_zone = ZoneInfo(applicant_tz), ZoneInfo(slot_timezone)
    except (ZoneInfoNotFoundError, TypeError):
        return "unclear", "Availability or slot timezone is not a recognized IANA timezone"
    slots = area_data.get("open_slots") or []
    if not windows:
        return "unclear", "No availability windows supplied"
    saw_valid = False
    # Compare weekly recurring local wall-time intervals by mapping a concrete
    # week to UTC; dates are chosen in a standard week and avoid DST transition.
    monday = date(2026, 12, 7)
    for window in windows:
        if not isinstance(window, dict):
            continue
        day = window.get("day")
        try:
            start_time = time.fromisoformat(window.get("from", ""))
            end_time = time.fromisoformat(window.get("to", ""))
            wd = WEEKDAYS[day]
        except (ValueError, TypeError, KeyError):
            continue
        if end_time <= start_time:
            continue
        saw_valid = True
        applicant_day = monday + timedelta(days=wd)
        a_start = datetime.combine(applicant_day, start_time, source_zone).astimezone(ZoneInfo("UTC"))
        a_end = datetime.combine(applicant_day, end_time, source_zone).astimezone(ZoneInfo("UTC"))
        for slot in slots:
            if not isinstance(slot, (list, tuple)) or len(slot) != 3:
                continue
            slot_day, slot_from, slot_to = slot
            try:
                slot_wd = WEEKDAYS[slot_day]
                s_date = monday + timedelta(days=slot_wd)
                s_start = datetime.combine(s_date, time.fromisoformat(slot_from), slot_zone).astimezone(ZoneInfo("UTC"))
                s_end = datetime.combine(s_date, time.fromisoformat(slot_to), slot_zone).astimezone(ZoneInfo("UTC"))
            except (ValueError, TypeError, KeyError):
                continue
            # Repeat slots on adjacent weeks so windows near UTC day boundaries
            # are compared with the correct local weekday.
            for shift in (-7, 0, 7):
                overlap = min(a_end, s_end + timedelta(days=shift)) - max(a_start, s_start + timedelta(days=shift))
                if overlap >= timedelta(minutes=60):
                    return "pass", f"Availability overlaps an open slot by at least 60 minutes ({day} {start_time.strftime('%H:%M')}-{end_time.strftime('%H:%M')} {applicant_tz})"
    if not saw_valid:
        return "unclear", "No usable availability window could be interpreted"
    return "fail", "No availability window overlaps an open slot by at least 60 minutes"


def check_area(application: dict[str, Any], area_id: str, areas: dict[str, Any], slot_timezone: str) -> list[dict[str, str]]:
    row = lambda check, result, detail: {"application_id": str(application.get("application_id", "")), "area_id": area_id, "check": check, "result": result, "detail": detail}
    area = areas.get(area_id)
    if not area:
        return [row("area_open", "unclear", "Requested area is not listed in areas.json")]
    if area.get("status") != "open":
        return [row("area_open", "fail", f"Area is not accepting new applicants (status: {area.get('status', 'unknown')})")]
    rows = [row("area_open", "pass", "Area is open to new applicants")]
    applicant = application.get("applicant") or {}
    age = age_on(applicant.get("date_of_birth"))
    stated_age = applicant.get("stated_age")
    stated_conflict = stated_age_conflicts(stated_age, age)
    if stated_conflict:
        rows.append(row("age", "unclear", f"Date of birth calculates age {age}, but stated_age is {stated_age!r}; staff confirmation is needed"))
    elif age is None:
        rows.append(row("age", "unclear", "A valid date_of_birth is needed to calculate age as of 2026-12-01"))
    elif age < int(area.get("min_age", 0)):
        rows.append(row("age", "fail", f"Age {age} is below the minimum age {area.get('min_age')}"))
    else:
        guardian_below = area.get("guardian_below")
        guardian = application.get("guardian")
        needs_guardian = guardian_below is not None and age < int(guardian_below)
        has_guardian = isinstance(guardian, dict) and isinstance(guardian.get("name"), str) and bool(guardian["name"].strip())
        if needs_guardian and not has_guardian:
            rows.append(row("age", "fail", f"Age {age} meets minimum {area.get('min_age')}, but a named guardian is required below age {guardian_below}"))
        elif needs_guardian:
            rows.append(row("age", "pass", f"Age {age} meets minimum {area.get('min_age')}; named guardian supplied as required below age {guardian_below}"))
        else:
            rows.append(row("age", "pass", f"Age {age} meets the minimum age {area.get('min_age')}; no guardian required"))
    induction_status, induction_detail = induction_result(application, str(area.get("induction", "")))
    rows.append(row("induction", induction_status, induction_detail))
    availability_status, availability_detail = availability_result(application, area, slot_timezone)
    rows.append(row("availability", availability_status, availability_detail))
    return rows


def evaluate_application(application: dict[str, Any], areas_data: dict[str, Any]) -> list[dict[str, str]]:
    areas = {a.get("area_id"): a for a in areas_data.get("areas", []) if isinstance(a, dict)}
    rows: list[dict[str, str]] = []
    for area_id in application.get("requested_areas", []):
        if isinstance(area_id, str):
            rows.extend(check_area(application, area_id, areas, areas_data.get("slot_timezone", "")))
    return rows
