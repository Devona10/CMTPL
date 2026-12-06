"""Structural validation for application JSON records."""
from __future__ import annotations

from typing import Any


def validate_application(value: Any) -> list[str]:
    """Return all required-field problems for one decoded JSON value."""
    if not isinstance(value, dict):
        return ["record must be a JSON object"]
    problems: list[str] = []
    app_id = value.get("application_id")
    if not isinstance(app_id, str) or not app_id.strip():
        problems.append("missing application_id")
    applicant = value.get("applicant")
    if not isinstance(applicant, dict):
        problems.append("applicant must be an object")
        applicant = {}
    if not isinstance(applicant.get("name"), str) or not applicant["name"].strip():
        problems.append("missing applicant name")
    if not any(isinstance(applicant.get(k), str) and applicant[k].strip() for k in ("email", "phone")):
        problems.append("missing contact information (email or phone)")
    areas = value.get("requested_areas")
    if not isinstance(areas, list) or not areas or not any(isinstance(a, str) and a.strip() for a in areas):
        problems.append("missing requested areas")
    elif any(not isinstance(area, str) or not area.strip() for area in areas):
        problems.append("requested_areas must contain only non-empty area IDs")
    return problems
