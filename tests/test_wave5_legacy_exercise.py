"""Exercise submission migration against a pre-Wave-5 SQLite schema."""

import sqlite3
from contextlib import closing
from pathlib import Path

from whiteboard.db import WhiteboardDB


def test_saved_legacy_exercise_migrates_and_retains_feedback(tmp_path: Path) -> None:
    path = tmp_path / "wave4.sqlite3"
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript("""
            CREATE TABLE exercises (
                id TEXT PRIMARY KEY, session_id TEXT NOT NULL, topic_id TEXT,
                subject TEXT NOT NULL DEFAULT 'Toán học', topic TEXT NOT NULL DEFAULT '',
                bloom_level TEXT NOT NULL DEFAULT 'apply', prompt_md TEXT NOT NULL,
                hints_json TEXT NOT NULL DEFAULT '[]', expected_solution TEXT NOT NULL DEFAULT '',
                verify_code TEXT NOT NULL DEFAULT '', student_answer TEXT NOT NULL DEFAULT '',
                verdict TEXT NOT NULL DEFAULT 'pending', feedback TEXT NOT NULL DEFAULT '',
                verified_by_python INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            INSERT INTO exercises (id, session_id, prompt_md, expected_solution, student_answer, verdict,
                feedback, verified_by_python, created_at, updated_at)
            VALUES ('exercise_legacy', 'session_legacy', 'Tính 1/2 + 1/3.', '5/6', '5/6', 'correct',
                'Kết quả đúng.', 1, '2026-01-01', '2026-01-01');
        """)

    db = WhiteboardDB(path)
    migrated = db.get_exercise("exercise_legacy")
    assert migrated["studentAnswer"] == "5/6"
    assert migrated["studentMethod"] == ""
    assert migrated["feedback"] == "Kết quả đúng."
    assert migrated["verdict"] == "correct"
    assert migrated["verifiedByPython"] is True

    db.update_exercise_submission(
        "exercise_legacy", student_answer="5/6", student_method="Quy đồng mẫu số.", verdict="correct",
        feedback="Kết quả đúng.", verified_by_python=True,
    )
    reopened = WhiteboardDB(path).get_exercise("exercise_legacy")
    assert reopened["studentMethod"] == "Quy đồng mẫu số."
    assert reopened["studentAnswer"] == "5/6"
