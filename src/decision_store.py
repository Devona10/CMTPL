"""SQLite persistence for human decisions and their immutable history."""
from __future__ import annotations

import csv
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DECISIONS = {"Book an induction", "Ask for more information", "Decline"}


def connect(db_path: str | Path = "database/decisions.sqlite3") -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS decisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        application_id TEXT NOT NULL,
        decision TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '',
        timestamp TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_decisions_application ON decisions(application_id, id)")
    db.commit()
    return db


def record_decision(application_id: str, decision: str, notes: str = "", db_path: str | Path = "database/decisions.sqlite3") -> int:
    if decision not in DECISIONS:
        raise ValueError(f"Decision must be one of: {', '.join(sorted(DECISIONS))}")
    if not application_id.strip():
        raise ValueError("application_id is required")
    if decision == "Decline" and not notes.strip():
        raise ValueError("A reason is required to decline")
    with closing(connect(db_path)) as db:
        cursor = db.execute("INSERT INTO decisions(application_id, decision, notes, timestamp) VALUES (?, ?, ?, ?)",
                            (application_id, decision, notes.strip(), datetime.now(timezone.utc).isoformat()))
        db.commit()
        return int(cursor.lastrowid)


def history(application_id: str, db_path: str | Path = "database/decisions.sqlite3") -> list[dict[str, Any]]:
    with closing(connect(db_path)) as db:
        return [dict(row) for row in db.execute("SELECT id, application_id, decision, notes, timestamp FROM decisions WHERE application_id=? ORDER BY id", (application_id,))]


def latest_decisions(db_path: str | Path = "database/decisions.sqlite3") -> list[dict[str, Any]]:
    with closing(connect(db_path)) as db:
        return [dict(row) for row in db.execute("""SELECT d.application_id, d.decision, d.notes, d.timestamp
            FROM decisions d JOIN (SELECT application_id, MAX(id) AS max_id FROM decisions GROUP BY application_id) latest ON latest.max_id=d.id
            ORDER BY d.application_id""")]


def export_decisions(path: str | Path, db_path: str | Path = "database/decisions.sqlite3") -> None:
    with closing(connect(db_path)) as db:
        rows = [dict(row) for row in db.execute("SELECT application_id, decision, notes, timestamp FROM decisions ORDER BY id")]
    with Path(path).open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=["application_id", "decision", "notes", "timestamp"])
        writer.writeheader()
        writer.writerows(rows)
