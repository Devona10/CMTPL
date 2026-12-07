"""Deterministic eligibility checks. These checks never make a final decision."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# The export date given in the data dictionary. It is only a fallback: the
# pipeline reads the real date from the "as_of" field of areas.json.
DEFAULT_AS_OF = date(2026, 12, 1)
WEEKDAYS = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}
MIN_OVERLAP = timedelta(minutes=60)


def as_of_date(areas_data: dict[str, Any]) -> date:
    """Return the date everything is judged on, taken from areas.json."""
    try:
        return date.fromisoformat(areas_data.get("as_of", ""))
    except (AttributeError, TypeError, ValueError):
        return DEFAULT_AS_OF


def age_on(dob: str, as_of: date = DEFAULT_AS_OF) -> int | None:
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


def induction_result(application: dict[str, Any], induction_code: str, as_of: date = DEFAULT_AS_OF) -> tuple[str, str]:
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


def _clock(value: Any) -> time:
    """Parse "HH:MM"; a single-digit hour such as "9:00" is accepted too."""
    return time.fromisoformat(value.strip().zfill(5))


def week_interval(day: Any, start: Any, end: Any, zone: ZoneInfo, monday: date) -> tuple[datetime, datetime] | None:
    """Turn one weekly window into a UTC start and end, or None if it cannot be read.

    An end time earlier than the start (for example 21:00 to 00:00) means the
    window runs past midnight, so it ends on the following day.
    """
    try:
        first_day = monday + timedelta(days=WEEKDAYS[day.strip()[:3].title()])
        start_time = _clock(start)
        end_time = _clock("00:00" if end.strip() == "24:00" else end)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    if end_time == start_time:
        return None  # zero minutes or a whole day: we cannot tell which
    last_day = first_day + timedelta(days=1) if end_time < start_time else first_day
    begins = datetime.combine(first_day, start_time, zone).astimezone(timezone.utc)
    ends = datetime.combine(last_day, end_time, zone).astimezone(timezone.utc)
    return begins, ends


def availability_result(application: dict[str, Any], area_data: dict[str, Any], slot_timezone: str, as_of: date = DEFAULT_AS_OF) -> tuple[str, str]:
    availability = application.get("availability")
    if not isinstance(availability, dict):
        availability = {}
    applicant_tz = availability.get("timezone")
    windows = availability.get("windows")
    if not isinstance(applicant_tz, str) or not applicant_tz or not isinstance(windows, list):
        return "unclear", "Availability timezone or windows are missing/unclear"
    try:
        source_zone, slot_zone = ZoneInfo(applicant_tz), ZoneInfo(slot_timezone)
    except (ZoneInfoNotFoundError, TypeError, ValueError):
        return "unclear", "Availability or slot timezone is not a recognized IANA timezone"
    if not windows:
        return "unclear", "No availability windows supplied"
    # Weekly windows have no date, so both sides are placed in the week that
    # contains as_of. Any daylight-saving offset is then the one in force on
    # the date everything else is judged on.
    monday = as_of - timedelta(days=as_of.weekday())
    slot_intervals = []
    for slot in area_data.get("open_slots") or []:
        if isinstance(slot, (list, tuple)) and len(slot) == 3:
            interval = week_interval(slot[0], slot[1], slot[2], slot_zone, monday)
            if interval:
                slot_intervals.append(interval)
    saw_valid = False
    for window in windows:
        if not isinstance(window, dict):
            continue
        interval = week_interval(window.get("day"), window.get("from"), window.get("to"), source_zone, monday)
        if interval is None:
            continue
        saw_valid = True
        window_start, window_end = interval
        for slot_start, slot_end in slot_intervals:
            # The same slot repeats every week. Trying the week before and
            # after catches windows that cross the Sunday/Monday boundary once
            # both sides are in the same time zone.
            for shift in (timedelta(days=-7), timedelta(0), timedelta(days=7)):
                overlap = min(window_end, slot_end + shift) - max(window_start, slot_start + shift)
                if overlap >= MIN_OVERLAP:
                    return "pass", f"Availability overlaps an open slot by at least 60 minutes ({window.get('day')} {window.get('from')}-{window.get('to')} {applicant_tz})"
    if not saw_valid:
        return "unclear", "No usable availability window could be interpreted"
    return "fail", "No availability window overlaps an open slot by at least 60 minutes"


def check_area(application: dict[str, Any], area_id: str, areas: dict[str, Any], slot_timezone: str, as_of: date = DEFAULT_AS_OF) -> list[dict[str, str]]:
    row = lambda check, result, detail: {"application_id": str(application.get("application_id", "")), "area_id": area_id, "check": check, "result": result, "detail": detail}
    area = areas.get(area_id)
    if not area:
        return [row("area_open", "unclear", "Requested area is not listed in areas.json")]
    if area.get("status") != "open":
        return [row("area_open", "fail", f"Area is not accepting new applicants (status: {area.get('status', 'unknown')})")]
    rows = [row("area_open", "pass", "Area is open to new applicants")]
    applicant = application.get("applicant") or {}
    age = age_on(applicant.get("date_of_birth"), as_of)
    stated_age = applicant.get("stated_age")
    stated_conflict = stated_age_conflicts(stated_age, age)
    if stated_conflict:
        rows.append(row("age", "unclear", f"Date of birth calculates age {age}, but stated_age is {stated_age!r}; staff confirmation is needed"))
    elif age is None:
        rows.append(row("age", "unclear", f"A valid date_of_birth is needed to calculate age as of {as_of.isoformat()}"))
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
    induction_status, induction_detail = induction_result(application, str(area.get("induction", "")), as_of)
    rows.append(row("induction", induction_status, induction_detail))
    availability_status, availability_detail = availability_result(application, area, slot_timezone, as_of)
    rows.append(row("availability", availability_status, availability_detail))
    return rows


def evaluate_application(application: dict[str, Any], areas_data: dict[str, Any]) -> list[dict[str, str]]:
    areas = {a.get("area_id"): a for a in areas_data.get("areas", []) if isinstance(a, dict)}
    as_of = as_of_date(areas_data)
    slot_timezone = areas_data.get("slot_timezone", "")
    rows: list[dict[str, str]] = []
    # dict.fromkeys keeps the order but drops an area listed twice, so each
    # requested area gets exactly one set of rows.
    for area_id in dict.fromkeys(a for a in application.get("requested_areas", []) if isinstance(a, str)):
        rows.extend(check_area(application, area_id, areas, slot_timezone, as_of))
    return rows
