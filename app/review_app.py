"""Local staff dashboard. All final choices are explicitly made by a person."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.decision_store import DECISIONS, export_decisions, history, latest_decisions, record_decision  # noqa: E402

DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output_groq_retry"
DB_PATH = ROOT / "database" / "decisions.sqlite3"


def load_records() -> tuple[list[dict], dict[str, dict], dict[str, dict], dict[str, list]]:
    apps_path, drafts_path = DATA_DIR / "applications.jsonl", OUTPUT_DIR / "drafts.jsonl"
    if not apps_path.exists() or not drafts_path.exists():
        return [], {}, {}, {}
    valid_by_id = {}
    for line in apps_path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and record.get("application_id"):
            valid_by_id[record["application_id"]] = record
    # Pipeline owns actual current-submission identity handling. Match its output IDs.
    ids = {json.loads(line)["application_id"] for line in drafts_path.read_text(encoding="utf-8-sig").splitlines() if line.strip()}
    apps = [r for r in valid_by_id.values() if r.get("application_id") in ids]
    drafts = {d["application_id"]: d for d in (json.loads(line) for line in drafts_path.read_text(encoding="utf-8-sig").splitlines() if line.strip())}
    checks: dict[str, list] = {}
    checks_path = OUTPUT_DIR / "rule_checks.csv"
    if checks_path.exists():
        for row in pd.read_csv(checks_path, keep_default_na=False).to_dict("records"):
            checks.setdefault(row["application_id"], []).append(row)
    latest = {d["application_id"]: d for d in latest_decisions(DB_PATH)}
    return apps, drafts, latest, checks


def main() -> None:
    st.set_page_config(page_title="Brasswork | Application review", page_icon="🛠️", layout="wide")
    st.title("Brasswork Makerspace")
    st.caption("Application review · AI drafts for staff review; people make every decision")
    apps, drafts, decisions, checks = load_records()
    if not apps:
        st.warning("No processed applications found. Run `python -m src.pipeline --input data --output output --offline` first.")
        st.stop()
    review_count = sum(bool(drafts.get(a["application_id"], {}).get("needs_review")) for a in apps)
    fail_ids = {aid for aid, rows in checks.items() if any(r.get("result") == "fail" for r in rows)}
    awaiting = sum(a["application_id"] not in decisions for a in apps)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Current applications", len(apps)); m2.metric("AI draft flags review", review_count); m3.metric("Rule failures", sum(a["application_id"] in fail_ids for a in apps)); m4.metric("Awaiting staff decision", awaiting)
    with st.sidebar:
        st.header("Find applications")
        query = st.text_input("Application ID or applicant name")
        areas = sorted({area for app in apps for area in app.get("requested_areas", [])})
        area_filter = st.selectbox("Requested area", ["All", *areas])
        review_filter = st.selectbox("AI review status", ["All", "Needs review", "No flag"])
        decision_filter = st.selectbox("Recorded decision", ["All", "Awaiting decision", *sorted(DECISIONS)])
    selected_apps = []
    for application in apps:
        aid, name = application["application_id"], (application.get("applicant") or {}).get("name", "")
        if query and query.casefold() not in f"{aid} {name}".casefold(): continue
        if area_filter != "All" and area_filter not in (application.get("requested_areas") or []): continue
        flag = bool(drafts.get(aid, {}).get("needs_review"))
        if review_filter == "Needs review" and not flag or review_filter == "No flag" and flag: continue
        decision = decisions.get(aid, {}).get("decision")
        if decision_filter == "Awaiting decision" and decision or decision_filter not in ("All", "Awaiting decision") and decision != decision_filter: continue
        selected_apps.append(application)
    st.subheader("Applications")
    labels = {f"{a['application_id']} · {(a.get('applicant') or {}).get('name', 'Unnamed')}" for a in selected_apps}
    choice = st.selectbox("Open application", sorted(labels) if labels else ["No matching applications"])
    if choice == "No matching applications": st.stop()
    app = next(a for a in selected_apps if choice.startswith(a["application_id"] + " ·"))
    aid = app["application_id"]
    applicant = app.get("applicant") or {}
    st.divider()
    st.header(f"{applicant.get('name', 'Unnamed applicant')} · {aid}")
    info, contact = st.columns(2)
    with info:
        st.markdown("#### Applicant information")
        st.write({"Date of birth": applicant.get("date_of_birth"), "Stated age": applicant.get("stated_age"), "Requested areas": app.get("requested_areas", [])})
        st.markdown("#### Experience and project")
        st.write({"Experience": app.get("experience"), "Project idea": app.get("project_idea")})
        st.markdown("#### Availability")
        st.write(app.get("availability"))
    with contact:
        st.markdown("#### Contact")
        st.write({"Email": applicant.get("email"), "Phone": applicant.get("phone"), "Emergency contact": app.get("emergency_contact"), "Guardian": app.get("guardian")})
        st.markdown("#### Existing inductions")
        st.write(app.get("inductions", []))
    st.subheader("Rule checks")
    st.dataframe(pd.DataFrame(checks.get(aid, [])), hide_index=True, use_container_width=True)
    draft = drafts.get(aid, {})
    st.subheader("AI-GENERATED DRAFT")
    st.caption("Draft for staff review only. The model does not decide eligibility or outcome.")
    st.write(draft.get("summary", "No draft available."))
    a, b = st.columns(2)
    with a:
        st.markdown("**Tags**"); st.write(draft.get("tags", []))
        st.markdown("**Suggested areas**"); st.write(draft.get("suggested_areas", []))
        st.markdown("**Evidence quotes**"); st.write(draft.get("evidence", []))
    with b:
        st.markdown("**Questions for staff**"); st.write(draft.get("questions_for_staff", []))
        st.markdown("**Reasons flagged for review**"); st.write(draft.get("review_reasons", []))
    st.subheader("Staff decision")
    with st.form(f"decision-{aid}"):
        decision = st.selectbox("Choose your decision", ["", *sorted(DECISIONS)], format_func=lambda x: "Select a decision" if x == "" else x)
        notes = st.text_area("Reason or notes (required for decline)")
        submitted = st.form_submit_button("Record staff decision")
        if submitted:
            if not decision: st.error("Select a decision before submitting.")
            elif decision == "Decline" and not notes.strip(): st.error("A reason is required to decline.")
            else:
                record_decision(aid, decision, notes, DB_PATH); st.success("Decision recorded in history."); st.rerun()
    st.markdown("#### Decision history")
    st.dataframe(pd.DataFrame(history(aid, DB_PATH)), hide_index=True, use_container_width=True)
    st.sidebar.download_button("Export decisions.csv", data=_export_bytes(), file_name="decisions.csv", mime="text/csv")


def _export_bytes() -> bytes:
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as stream: path = Path(stream.name)
    try:
        export_decisions(path, DB_PATH)
        return path.read_bytes()
    finally:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
