"""Command-line application processing pipeline."""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from .deduplicator import keep_latest
from .drafter import FALLBACK, draft_application
from .llm_client import LLMError, load_config
from .rule_engine import as_of_date, evaluate_application
from .validator import validate_application

PROGRESS_EVERY = 10  # in online mode, report after this many drafts
APPLICATION_ID = re.compile(r'"application_id"\s*:\s*"([^"]*)"')


def read_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    valid, rejected = [], []
    seen_ids: set[str] = set()
    with path.open("r", encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                rejected.append({"line_number": line_number, "application_id": "", "reason": "blank line"})
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                # A cut-off line usually still starts with its ID, so staff can
                # see which application was lost.
                found = APPLICATION_ID.search(line)
                rejected.append({"line_number": line_number, "application_id": found.group(1) if found else "", "reason": f"malformed JSON: {exc.msg}"})
                continue
            application_id = record.get("application_id", "") if isinstance(record, dict) else ""
            errors = validate_application(record)
            if errors:
                rejected.append({"line_number": line_number, "application_id": application_id, "reason": "; ".join(errors)})
                continue
            if application_id in seen_ids:
                rejected.append({"line_number": line_number, "application_id": application_id, "reason": "duplicate application_id; IDs must be unique per submission"})
                continue
            seen_ids.add(application_id)
            record["_line_number"] = line_number
            valid.append(record)
    return valid, rejected


def _write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def run_pipeline(input_dir: str | Path, output_dir: str | Path, offline: bool = False) -> dict[str, Any]:
    input_dir, output_dir = Path(input_dir), Path(output_dir)
    if not offline:
        load_config()  # raises LLMError now, before any work, if no endpoint is set
    output_dir.mkdir(parents=True, exist_ok=True)
    records, rejected = read_jsonl(input_dir / "applications.jsonl")
    current, superseded = keep_latest(records)
    areas_data = json.loads((input_dir / "areas.json").read_text(encoding="utf-8-sig"))
    as_of = as_of_date(areas_data)
    checks = [row for app in current for row in evaluate_application(app, areas_data)]
    drafts = []
    for number, app in enumerate(current, 1):
        drafts.append(draft_application(app, offline=offline, as_of=as_of))
        if not offline and (number % PROGRESS_EVERY == 0 or number == len(current)):
            print(f"drafted {number}/{len(current)}", file=sys.stderr, flush=True)
    _write_csv(output_dir / "rejected.csv", ["line_number", "application_id", "reason"], rejected)
    _write_csv(output_dir / "superseded.csv", ["application_id", "replaced_by"], superseded)
    _write_csv(output_dir / "rule_checks.csv", ["application_id", "area_id", "check", "result", "detail"], checks)
    with (output_dir / "drafts.jsonl").open("w", encoding="utf-8") as stream:
        for draft in drafts:
            stream.write(json.dumps(draft, ensure_ascii=False) + "\n")
    return {"as_of": as_of.isoformat(), "valid": len(records), "current": len(current), "superseded": len(superseded),
            "rejected": len(rejected), "rule_checks": len(checks), "drafts": len(drafts),
            "drafted_by": dict(Counter(draft["drafted_by"] for draft in drafts))}


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and draft Brasswork Makerspace applications")
    parser.add_argument("--input", default="data", help="Directory containing applications.jsonl and areas.json")
    parser.add_argument("--output", default="output", help="Directory for generated outputs")
    parser.add_argument("--offline", action="store_true", help="Use deterministic local drafting without network access")
    args = parser.parse_args()
    try:
        stats = run_pipeline(args.input, args.output, args.offline)
    except LLMError as exc:
        # Prints the message and exits with status 2.
        parser.error(f"{exc}. Add --offline to run without a model.")
    print(json.dumps(stats, indent=2))
    fallbacks = stats["drafted_by"].get(FALLBACK, 0)
    if fallbacks:
        print(f"WARNING: the model's draft could not be used for {fallbacks} of {stats['drafts']} applications. "
              f'Those drafts are marked "drafted_by": "{FALLBACK}" and say why in review_reasons.', file=sys.stderr)


if __name__ == "__main__":
    main()
