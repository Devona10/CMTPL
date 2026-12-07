"""Executable, reproducible evaluation for the labelled drafting sample."""
from __future__ import annotations

import json
import argparse
import time
from pathlib import Path
from typing import Any

from .drafter import ALLOWED_TAGS, draft_application
from .llm_client import LLMError, load_config


def _scores(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def evaluate(labelled_path: str | Path, output_path: str | Path, offline: bool = True, repeat_runs: int = 3) -> str:
    rows = [json.loads(line) for line in Path(labelled_path).read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    predictions: list[dict[str, Any]] = []
    elapsed: list[float] = []
    for row in rows:
        app = {"application_id": row.get("sample_id", ""), "experience": row.get("experience", ""), "project_idea": row.get("project_idea", ""), "requested_areas": [], "applicant": {"name": "Labelled sample", "date_of_birth": "2000-01-01"}, "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "10:00", "to": "11:00"}]}}
        before = time.perf_counter()
        pred = draft_application(app, offline=offline)
        elapsed.append(time.perf_counter() - before)
        predictions.append(pred)
    all_tags = sorted(ALLOWED_TAGS)
    tag_stats = {}
    for tag in all_tags:
        tp = sum(tag in r.get("expected_tags", []) and tag in p["tags"] for r, p in zip(rows, predictions))
        fp = sum(tag not in r.get("expected_tags", []) and tag in p["tags"] for r, p in zip(rows, predictions))
        fn = sum(tag in r.get("expected_tags", []) and tag not in p["tags"] for r, p in zip(rows, predictions))
        tag_stats[tag] = _scores(tp, fp, fn)
    actual = [bool(r.get("expected_needs_review")) for r in rows]
    predicted = [bool(p.get("needs_review")) for p in predictions]
    tp = sum(a and p for a, p in zip(actual, predicted))
    tn = sum(not a and not p for a, p in zip(actual, predicted))
    fp = sum(not a and p for a, p in zip(actual, predicted))
    fn = sum(a and not p for a, p in zip(actual, predicted))
    precision, recall, f1 = _scores(tp, fp, fn)
    accuracy = (tp + tn) / len(rows) if rows else 0.0
    disagreements = [(r.get("sample_id"), r.get("expected_tags", []), p["tags"], actual[i], predicted[i]) for i, (r, p) in enumerate(zip(rows, predictions)) if sorted(r.get("expected_tags", [])) != sorted(p["tags"]) or actual[i] != predicted[i]]
    variation_checks = variation_changes = 0
    for row in rows:
        app = {"application_id": row.get("sample_id", ""), "experience": row.get("experience", ""), "project_idea": row.get("project_idea", ""), "requested_areas": [], "applicant": {"date_of_birth": "2000-01-01"}, "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "10:00", "to": "11:00"}]}}
        runs = []
        for _ in range(max(1, repeat_runs)):
            draft = draft_application(app, offline=offline)
            runs.append((tuple(draft["tags"]), bool(draft["needs_review"]), draft["summary"]))
        variation_checks += len(runs) - 1
        variation_changes += sum(run != runs[0] for run in runs[1:])
    lines = ["# Draft evaluation", "", f"- Sample size: {len(rows)}", f"- Mode: {'offline deterministic' if offline else 'configured LLM'}", f"- Average drafting time: {sum(elapsed) / len(elapsed) * 1000 if elapsed else 0:.3f} ms per sample", "", "## Tag performance", "", "| Tag | Precision | Recall | F1 |", "|---|---:|---:|---:|"]
    lines += [f"| {tag} | {v[0]:.3f} | {v[1]:.3f} | {v[2]:.3f} |" for tag, v in tag_stats.items()]
    lines += ["", "## Needs review", "", f"- Accuracy: {accuracy:.3f}", f"- Precision: {precision:.3f}", f"- Recall: {recall:.3f}", f"- F1: {f1:.3f}", "", "| | Predicted no | Predicted yes |", "|---|---:|---:|", f"| Actual no | {tn} | {fp} |", f"| Actual yes | {fn} | {tp} |", "", "## Disagreements", ""]
    lines += [f"- {sid}: tags expected={expected_tags}, predicted={pred_tags}; needs_review expected={expected_review}, predicted={pred_review}" for sid, expected_tags, pred_tags, expected_review, pred_review in disagreements] or ["- None."]
    lines += ["", "## Repeated-run variation", "", f"- Changed output comparisons: {variation_changes}/{variation_checks} ({variation_changes / variation_checks if variation_checks else 0:.3f})", "", "## Limitations", "", "The labelled set contains only 30 short examples. These metrics describe this sample and do not establish performance on other applicants, areas, languages, or uncommon edge cases. The sample has no laser_cutting positives or predictions, so its zero precision/recall/F1 use a zero-when-undefined convention. The offline keyword baseline was developed against the provided synthetic examples, so these scores are an in-sample check rather than an independent test. In offline mode repeated runs are expected to be identical; this does not measure hosted model variability.", ""]
    report = "\n".join(lines)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text(report, encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate drafting against the labelled sample")
    parser.add_argument("--input", default="data/labelled_sample.jsonl")
    parser.add_argument("--output", default="output/eval.md")
    parser.add_argument("--online", action="store_true", help="Use the configured model endpoint")
    args = parser.parse_args()
    if args.online:
        try:
            load_config()  # stop now, with a clear message, if no endpoint is set
        except LLMError as exc:
            parser.error(f"{exc}. Leave out --online to evaluate the offline drafts.")
    print(evaluate(args.input, args.output, offline=not args.online))


if __name__ == "__main__":
    main()
