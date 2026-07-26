"""SQLite storage — zero-cost local fallback when Supabase is not configured."""

import sqlite3
import uuid
from datetime import date, timedelta
from pathlib import Path

from config import settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS slots (
    id TEXT PRIMARY KEY,
    department TEXT NOT NULL,
    date TEXT NOT NULL,
    time TEXT NOT NULL,
    is_booked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS appointments (
    id TEXT PRIMARY KEY,
    slot_id TEXT REFERENCES slots(id),
    patient_name TEXT NOT NULL,
    date_of_birth TEXT,
    reason TEXT,
    department TEXT NOT NULL,
    callback_number TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS call_logs (
    id TEXT PRIMARY KEY,
    call_sid TEXT,
    transcript TEXT,
    final_state TEXT,
    intent TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_slots_dept_date ON slots(department, date, is_booked);
"""


def _connect() -> sqlite3.Connection:
    path = Path(settings.SQLITE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(_SCHEMA)


def seed_slots(days: int = 14) -> int:
    """Create sample appointment slots if the table is empty."""
    init_db()
    departments = ["primary_care", "cardiology", "dermatology", "pediatrics"]
    times = ["09:00", "10:30", "14:00", "15:30"]

    with _connect() as conn:
        count = conn.execute("SELECT COUNT(*) FROM slots").fetchone()[0]
        if count > 0:
            return 0

        rows = []
        for day_offset in range(days):
            slot_date = (date.today() + timedelta(days=day_offset + 1)).isoformat()
            if date.fromisoformat(slot_date).weekday() == 6:
                continue
            for dept in departments:
                for slot_time in times:
                    rows.append((str(uuid.uuid4()), dept, slot_date, slot_time, 0))

        conn.executemany(
            "INSERT INTO slots (id, department, date, time, is_booked) VALUES (?, ?, ?, ?, ?)",
            rows,
        )
        return len(rows)


def find_available_slot(department: str, slot_date: str, slot_time: str) -> dict | None:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM slots
            WHERE department = ? AND date = ? AND time = ? AND is_booked = 0
            """,
            (department, slot_date, slot_time),
        ).fetchone()
        return dict(row) if row else None


def find_next_available(department: str, from_date: str) -> dict | None:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM slots
            WHERE department = ? AND date >= ? AND is_booked = 0
            ORDER BY date, time LIMIT 1
            """,
            (department, from_date),
        ).fetchone()
        return dict(row) if row else None


def list_slots_on_date(department: str, slot_date: str) -> list[dict]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM slots
            WHERE department = ? AND date = ? AND is_booked = 0
            ORDER BY time
            """,
            (department, slot_date),
        ).fetchall()
        return [dict(row) for row in rows]


def book_slot(slot_id: str, patient_name: str, reason: str, department: str) -> str:
    init_db()
    appointment_id = str(uuid.uuid4())
    with _connect() as conn:
        conn.execute("UPDATE slots SET is_booked = 1 WHERE id = ?", (slot_id,))
        conn.execute(
            """
            INSERT INTO appointments (id, slot_id, patient_name, reason, department)
            VALUES (?, ?, ?, ?, ?)
            """,
            (appointment_id, slot_id, patient_name, reason, department),
        )
    return appointment_id


def log_call(call_sid: str, transcript: list, final_state: str, intent: str | None) -> None:
    import json

    init_db()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO call_logs (id, call_sid, transcript, final_state, intent)
            VALUES (?, ?, ?, ?, ?)
            """,
            (str(uuid.uuid4()), call_sid, json.dumps(transcript), final_state, intent),
        )
