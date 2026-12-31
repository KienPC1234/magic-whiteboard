import sqlite3
from contextlib import closing

import pytest

from whiteboard import db_schema
from whiteboard.db import WhiteboardDB
from whiteboard.models import ElementCreate


def _create_legacy_db(path):
    db = WhiteboardDB(path)
    session = db.create_session("Legacy session")
    assert session.activePageId is not None
    db.add_element(session.id, session.activePageId, ElementCreate(type="text", content="Original note"))
    with db._connect() as conn:
        conn.execute("ALTER TABLE sessions DROP COLUMN folder_id")
        conn.execute("ALTER TABLE exercises DROP COLUMN student_method")
        conn.execute("PRAGMA user_version=0")
    return session


def test_additive_upgrade_keeps_sessions_and_creates_sqlite_backup(tmp_path):
    path = tmp_path / "board.db"
    session = _create_legacy_db(path)
    db = WhiteboardDB(path)
    assert db.get_session(session.id).title == "Legacy session"
    assert db.get_elements(session.activePageId)[0].content == "Original note"
    with db._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db_schema.SCHEMA_VERSION
        assert "student_method" in {row[1] for row in conn.execute("PRAGMA table_info(exercises)")}
    WhiteboardDB(path)
    (backup,) = tmp_path.glob("board.db.before-v1-*.backup")
    with closing(sqlite3.connect(backup)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
        assert conn.execute("SELECT title FROM sessions WHERE id = ?", (session.id,)).fetchone()[0] == "Legacy session"


def test_migration_failure_rolls_back_earlier_schema_changes(tmp_path, monkeypatch):
    path = tmp_path / "board.db"
    _create_legacy_db(path)
    monkeypatch.setattr(db_schema, "_LEGACY_COLUMNS", (
        ("sessions", "folder_id", "TEXT"),
        ("nonexistent_table", "column_to_add", "TEXT"),
    ))
    with pytest.raises(sqlite3.OperationalError):
        WhiteboardDB(path)
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
        assert "folder_id" not in {row[1] for row in conn.execute("PRAGMA table_info(sessions)")}
