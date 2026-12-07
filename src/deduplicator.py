"""Conservative identity matching and latest-submission selection."""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any


def _norm_email(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    return "".join(ch for ch in value.strip().casefold() if unicodedata.category(ch) != "Cf")


def _norm_phone(value: Any) -> str:
    digits = re.sub(r"\D", "", value) if isinstance(value, str) else ""
    # Treat Indian local numbers with/without country prefix consistently, but
    # require at least 10 digits to avoid matching incomplete values.
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits if len(digits) >= 10 else ""


def identity_key(record: dict[str, Any]) -> tuple[str, str] | None:
    applicant = record.get("applicant") or {}
    if not isinstance(applicant, dict):
        return None
    name = " ".join(applicant.get("name", "").split()).casefold() if isinstance(applicant.get("name"), str) else ""
    if not name:
        return None
    email = _norm_email(applicant.get("email"))
    phone = _norm_phone(applicant.get("phone"))
    # Pair exact contact with exact normalized full name. This avoids merging
    # family members who share an email address or phone. Names alone are never
    # used, and fuzzy name similarity is intentionally avoided.
    return ("email+name", f"{email}|{name}") if email else (("phone+name", f"{phone}|{name}") if phone else None)


def _submitted_key(record: dict[str, Any], order: int) -> tuple[datetime, int]:
    raw = record.get("submitted_at", "")
    try:
        when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        else:
            when = when.astimezone(timezone.utc)
    except (AttributeError, ValueError, TypeError):
        # A missing or unreadable date (null, a number, free text) sorts first,
        # so it never replaces a submission that has a real date.
        when = datetime.min.replace(tzinfo=timezone.utc)
    return when, order


def keep_latest(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Keep the latest by identity; tie-break by later input line."""
    groups: dict[tuple[str, str] | tuple[str, str, int], list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    for index, record in enumerate(records):
        key = identity_key(record)
        # Records without a reliable contact remain distinct.
        groups[key if key is not None else ("single", str(index), index)].append((index, record))
    current: list[dict[str, Any]] = []
    superseded: list[dict[str, str]] = []
    for group in groups.values():
        ordered = sorted(group, key=lambda item: _submitted_key(item[1], item[0]))
        winner = ordered[-1][1]
        current.append(winner)
        for _, old in ordered[:-1]:
            # Repeated copies of the same submission ID are duplicate input
            # lines, not separate submissions; a self-replacement is misleading.
            if old.get("application_id") == winner.get("application_id"):
                continue
            superseded.append({"application_id": str(old.get("application_id", "")), "replaced_by": str(winner.get("application_id", ""))})
    current.sort(key=lambda r: r.get("_line_number", 0))
    return current, superseded
