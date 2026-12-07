"""Validate applications, checkpoint drafts and atomically publish outputs."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from .deduplicator import keep_latest
from .drafter import FALLBACK, MAX_FIELD_CHARS, SYSTEM_PROMPT, draft_application
from .llm_client import LLMError, load_config
from .rule_engine import as_of_date, evaluate_application
from .validator import validate_application

PROGRESS_EVERY = 10
APPLICATION_ID = re.compile(r'"application_id"\s*:\s*"([^"]*)"')
STATE_FILE = ".pipeline_state.json"
logger = logging.getLogger(__name__)


def read_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    valid, rejected, seen_ids = [], [], set()
    with path.open("r", encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                rejected.append({"line_number": line_number, "application_id": "", "reason": "blank line"})
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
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


def _canonical_hash(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _input_fingerprint(app: dict[str, Any]) -> str:
    return _canonical_hash({k: v for k, v in app.items() if k != "_line_number"})


def _config_fingerprint(offline: bool, as_of: Any, model: str = "", base: str = "") -> str:
    return _canonical_hash({"offline": offline, "as_of": str(as_of), "model": model, "base_url": base,
                            "prompt": hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest(),
                            "max_field_chars": MAX_FIELD_CHARS})


def _atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _atomic_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    import io
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    _atomic_text(path, "\ufeff" + stream.getvalue())


def _read_saved_drafts(path: Path) -> list[dict[str, Any]]:
    file = path / "drafts.jsonl" if path.is_dir() else path
    if not file.exists():
        return []
    drafts = []
    with file.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                draft = json.loads(line)
                if isinstance(draft, dict) and draft.get("application_id"):
                    drafts.append(draft)
    return drafts


def _load_state(path: Path) -> dict[str, Any]:
    state_path = path / STATE_FILE
    if state_path.exists():
        try:
            value = json.loads(state_path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}
    return {}


def _legacy_draft_compatible(draft: dict[str, Any], app: dict[str, Any], model: str) -> bool:
    """Conservative compatibility check for old output without fingerprints."""
    if draft.get("drafted_by") != "llm" or draft.get("model") != model:
        return False
    requested = set(app.get("requested_areas", []))
    if any(not isinstance(item, dict) or item.get("area_id") not in requested
           for item in draft.get("suggested_areas", [])):
        return False
    for item in draft.get("evidence", []):
        if not isinstance(item, dict) or item.get("field") not in {"experience", "project_idea"}:
            return False
        source = str(app.get(item["field"]) or "")
        if not isinstance(item.get("quote"), str) or item["quote"] not in source:
            return False
    return True


def run_pipeline(input_dir: str | Path, output_dir: str | Path, offline: bool = False,
                 resume_from: str | Path | None = None, retry_fallbacks: bool = False,
                 overwrite: bool = False) -> dict[str, Any]:
    input_dir, output_dir = Path(input_dir), Path(output_dir)
    resume_path = Path(resume_from) if resume_from else None
    if not offline:
        base, model, _ = load_config()
    else:
        base, model = "", ""
    records, rejected = read_jsonl(input_dir / "applications.jsonl")
    current, superseded = keep_latest(records)
    areas_data = json.loads((input_dir / "areas.json").read_text(encoding="utf-8-sig"))
    as_of = as_of_date(areas_data)
    checks = [row for app in current for row in evaluate_application(app, areas_data)]

    exists_nonempty = output_dir.exists() and any(output_dir.iterdir())
    same_output_resume = resume_path is not None and resume_path.resolve() == output_dir.resolve()
    if exists_nonempty and not overwrite and not (same_output_resume and (output_dir / STATE_FILE).exists()):
        raise LLMError(f"output directory already exists and is not empty: {output_dir}; choose a new destination or pass overwrite explicitly")
    if retry_fallbacks and resume_path is None:
        raise LLMError("--retry-fallbacks requires --resume-from")
    if retry_fallbacks and resume_path.resolve() == output_dir.resolve():
        raise LLMError("retry-fallbacks requires a distinct --output destination; the source will not be replaced")

    saved = _read_saved_drafts(resume_path) if resume_path else []
    saved_by_id = {d["application_id"]: d for d in saved}
    state = _load_state(resume_path) if resume_path and resume_path.is_dir() else {}
    state_apps = state.get("applications", {}) if isinstance(state.get("applications", {}), dict) else {}
    config_fp = _config_fingerprint(offline, as_of, model, base)
    fallback_ids = {aid for aid, d in saved_by_id.items() if d.get("drafted_by") == FALLBACK}
    if retry_fallbacks and not fallback_ids:
        raise LLMError("the resume source contains no offline_fallback drafts to retry")

    output_dir.mkdir(parents=True, exist_ok=True)
    # Carry existing fingerprints through a new destination so the retry output
    # itself can be resumed safely.
    draft_by_id: dict[str, dict[str, Any]] = {}
    state_apps_out: dict[str, Any] = {}

    def checkpoint() -> None:
        partial = [draft_by_id[str(item["application_id"])] for item in current
                   if str(item["application_id"]) in draft_by_id]
        _atomic_text(output_dir / "drafts.jsonl", "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in partial))
        _atomic_text(output_dir / STATE_FILE, json.dumps({"version": 1, "applications": state_apps_out},
                                                         ensure_ascii=False, sort_keys=True) + "\n")

    for app in current:
        aid = str(app["application_id"])
        input_fp = _input_fingerprint(app)
        prior, meta = saved_by_id.get(aid), state_apps.get(aid, {})
        matching = bool(prior and meta and meta.get("input_fingerprint") == input_fp and
                        meta.get("config_fingerprint") == config_fp and prior.get("drafted_by") == "llm")
        should_retry = retry_fallbacks and aid in fallback_ids
        should_draft = should_retry or not matching
        if retry_fallbacks and aid not in fallback_ids:
            if prior and prior.get("drafted_by") == "llm":
                # The explicitly requested fallback-only operation preserves
                # successful source drafts even when an older run lacks the
                # private fingerprints. Validate model, areas and quotes first.
                if not meta and not _legacy_draft_compatible(prior, app, model):
                    raise LLMError(f"cannot safely reuse legacy LLM draft for {aid}; its model or source evidence does not match")
                if meta and (meta.get("input_fingerprint") != input_fp or meta.get("config_fingerprint") != config_fp):
                    raise LLMError(f"cannot safely reuse LLM draft for {aid}; input or drafting configuration changed")
                draft_by_id[aid] = prior
                state_apps_out[aid] = {"input_fingerprint": input_fp, "config_fingerprint": config_fp}
                logger.info("pipeline application_id=%s action=reused origin=llm", aid)
                checkpoint()
                continue
            if prior:
                draft_by_id[aid] = prior
                state_apps_out[aid] = {"input_fingerprint": input_fp, "config_fingerprint": config_fp}
                checkpoint()
                continue
            raise LLMError(f"retry source is missing current application {aid}")
        if not should_draft:
            draft_by_id[aid] = prior
            state_apps_out[aid] = {"input_fingerprint": input_fp, "config_fingerprint": config_fp}
            logger.info("pipeline application_id=%s action=reused origin=llm", aid)
            checkpoint()
            continue
        draft = draft_application(app, offline=offline, as_of=as_of)
        draft_by_id[aid] = draft
        state_apps_out[aid] = {"input_fingerprint": input_fp, "config_fingerprint": config_fp}
        action = "fell_back" if draft.get("drafted_by") == FALLBACK else "regenerated"
        logger.info("pipeline application_id=%s action=%s origin=%s", aid, action, draft.get("drafted_by"))
        # A checkpoint after each completed app lets an interrupted run recover.
        checkpoint()
        if not offline and len(draft_by_id) % PROGRESS_EVERY == 0:
            print(f"drafted {len(draft_by_id)}/{len(current)}", file=sys.stderr, flush=True)

    drafts = [draft_by_id[str(app["application_id"])] for app in current]
    _atomic_csv(output_dir / "rejected.csv", ["line_number", "application_id", "reason"], rejected)
    _atomic_csv(output_dir / "superseded.csv", ["application_id", "replaced_by"], superseded)
    _atomic_csv(output_dir / "rule_checks.csv", ["application_id", "area_id", "check", "result", "detail"], checks)
    _atomic_text(output_dir / "drafts.jsonl", "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in drafts))
    _atomic_text(output_dir / STATE_FILE, json.dumps({"version": 1, "applications": state_apps_out}, ensure_ascii=False, sort_keys=True) + "\n")
    return {"as_of": as_of.isoformat(), "valid": len(records), "current": len(current), "superseded": len(superseded),
            "rejected": len(rejected), "rule_checks": len(checks), "drafts": len(drafts),
            "drafted_by": dict(Counter(draft["drafted_by"] for draft in drafts))}


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and draft Brasswork Makerspace applications")
    parser.add_argument("--input", default="data", help="Directory containing applications.jsonl and areas.json")
    parser.add_argument("--output", default="output", help="Directory for generated outputs")
    parser.add_argument("--offline", action="store_true", help="Use deterministic local drafting without network access")
    parser.add_argument("--resume-from", help="Reuse/checkpoint drafts from a previous output directory")
    parser.add_argument("--retry-fallbacks", action="store_true", help="Retry only offline_fallback drafts from --resume-from")
    parser.add_argument("--overwrite", action="store_true", help="Explicitly allow replacing files in the output directory")
    args = parser.parse_args()
    try:
        stats = run_pipeline(args.input, args.output, args.offline, args.resume_from, args.retry_fallbacks, args.overwrite)
    except LLMError as exc:
        parser.error(str(exc) + (". Add --offline to run without a model." if not args.offline else ""))
    print(json.dumps(stats, indent=2))
    fallbacks = stats["drafted_by"].get(FALLBACK, 0)
    if fallbacks:
        print(f"WARNING: the model's draft could not be used for {fallbacks} of {stats['drafts']} applications. Those drafts are marked drafted_by={FALLBACK}.", file=sys.stderr)


if __name__ == "__main__":
    main()
