"""SQLite schema initialization and additive migrations."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

SCHEMA_VERSION = 2

_SCHEMA_SQL = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS folders (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    parent_id TEXT,
    color TEXT NOT NULL DEFAULT '#2563eb',
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_folders_parent ON folders(parent_id, sort_order);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT 'Toán học',
    folder_id TEXT,
    active_page_id TEXT,
    viewport_json TEXT NOT NULL,
    selection_ids_json TEXT NOT NULL DEFAULT '[]',
    selection_box_json TEXT,
    theme TEXT NOT NULL DEFAULT 'light',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    title TEXT NOT NULL,
    index_order INTEGER NOT NULL DEFAULT 0,
    background TEXT NOT NULL DEFAULT 'grid',
    document_id TEXT,
    document_page INTEGER,
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS elements (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    page_id TEXT NOT NULL,
    type TEXT NOT NULL,
    author TEXT NOT NULL,
    z_index INTEGER NOT NULL DEFAULT 1,
    data_json TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    transaction_id TEXT,
    deleted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE,
    FOREIGN KEY (page_id) REFERENCES pages(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_elements_page ON elements(page_id, deleted, z_index);

CREATE TABLE IF NOT EXISTS transactions (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    page_id TEXT NOT NULL,
    author TEXT NOT NULL,
    label TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    changed_fields_json TEXT,
    undone INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pending_prompts (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    page_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    question TEXT NOT NULL,
    hint TEXT NOT NULL DEFAULT '',
    focus_element_ids_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'waiting',
    student_response TEXT,
    context_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_pending_prompts_session ON pending_prompts(session_id, status, created_at);
CREATE INDEX IF NOT EXISTS idx_transactions_lookup ON transactions(session_id, undone, page_id, author);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    page_id TEXT NOT NULL,
    author TEXT NOT NULL,
    event_type TEXT NOT NULL,
    transaction_id TEXT,
    element_id TEXT,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id, id);

CREATE TABLE IF NOT EXISTS questions (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    page_id TEXT NOT NULL,
    prompt TEXT NOT NULL,
    action_type TEXT NOT NULL DEFAULT 'ask',
    status TEXT NOT NULL DEFAULT 'pending',
    element_ids_json TEXT NOT NULL DEFAULT '[]',
    bbox_json TEXT,
    screenshot_path TEXT,
    context_text TEXT NOT NULL DEFAULT '',
    math_sources_json TEXT NOT NULL DEFAULT '[]',
    agent_response TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    page_count INTEGER NOT NULL DEFAULT 1,
    extracted_text_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lectures (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    page_id TEXT NOT NULL,
    title TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT 'Toán học',
    summary TEXT NOT NULL DEFAULT '',
    current_step_id TEXT,
    reading_mode TEXT NOT NULL DEFAULT 'all',
    scroll_y REAL NOT NULL DEFAULT 0.0,
    last_selection_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lecture_steps (
    id TEXT PRIMARY KEY,
    lecture_id TEXT NOT NULL,
    step_id TEXT NOT NULL,
    index_order INTEGER NOT NULL DEFAULT 0,
    data_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'unread',
    bookmarked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (lecture_id) REFERENCES lectures(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_lecture_steps ON lecture_steps(lecture_id, index_order);

CREATE TABLE IF NOT EXISTS classroom_agents (
    session_id TEXT PRIMARY KEY,
    conversation_id TEXT,
    workspace_path TEXT NOT NULL,
    pid INTEGER,
    status TEXT NOT NULL DEFAULT 'IDLE',
    status_message TEXT NOT NULL DEFAULT '',
    context_summary TEXT NOT NULL DEFAULT '',
    last_activity TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    request_id TEXT,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed',
    context_json TEXT NOT NULL DEFAULT '{}',
    attachments_json TEXT NOT NULL DEFAULT '[]',
    duration_seconds REAL,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_session ON chat_messages(session_id, created_at);
CREATE INDEX IF NOT EXISTS idx_chat_req_role_status ON chat_messages(session_id, request_id, role, status);

CREATE TABLE IF NOT EXISTS learner_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    goals_json TEXT NOT NULL DEFAULT '[]',
    preferred_style TEXT NOT NULL DEFAULT 'Trực giác trước, công thức sau',
    subjects_json TEXT NOT NULL DEFAULT '["Toán học", "Vật lý", "Xác suất Thống kê"]',
    onboarded_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS topic_mastery (
    id TEXT PRIMARY KEY,
    subject TEXT NOT NULL,
    topic TEXT NOT NULL,
    level INTEGER NOT NULL DEFAULT 0,
    evidence TEXT NOT NULL DEFAULT '',
    last_session_id TEXT,
    updated_at TEXT NOT NULL,
    UNIQUE(subject, topic)
);
CREATE INDEX IF NOT EXISTS idx_mastery_subject ON topic_mastery(subject, level);

CREATE TABLE IF NOT EXISTS exercises (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    topic_id TEXT,
    subject TEXT NOT NULL DEFAULT 'Toán học',
    topic TEXT NOT NULL DEFAULT '',
    bloom_level TEXT NOT NULL DEFAULT 'apply',
    prompt_md TEXT NOT NULL,
    hints_json TEXT NOT NULL DEFAULT '[]',
    expected_solution TEXT NOT NULL DEFAULT '',
    verify_code TEXT NOT NULL DEFAULT '',
    student_answer TEXT NOT NULL DEFAULT '',
    student_method TEXT NOT NULL DEFAULT '',
    verdict TEXT NOT NULL DEFAULT 'pending',
    feedback TEXT NOT NULL DEFAULT '',
    verified_by_python INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_exercises_session ON exercises(session_id, created_at);

CREATE TABLE IF NOT EXISTS review_items (
    id TEXT PRIMARY KEY,
    topic_id TEXT,
    subject TEXT NOT NULL,
    topic TEXT NOT NULL,
    due_date TEXT NOT NULL,
    interval_days INTEGER NOT NULL DEFAULT 1,
    last_result TEXT NOT NULL DEFAULT 'new',
    mistake_notes TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    UNIQUE(subject, topic)
);
CREATE INDEX IF NOT EXISTS idx_review_due ON review_items(due_date);

CREATE TABLE IF NOT EXISTS learner_misconceptions (
    id TEXT PRIMARY KEY,
    subject TEXT NOT NULL DEFAULT 'Toán học',
    topic TEXT NOT NULL,
    concept TEXT NOT NULL,
    observed_mistake TEXT NOT NULL,
    evidence TEXT NOT NULL DEFAULT '',
    evidence_count INTEGER NOT NULL DEFAULT 1,
    confidence REAL NOT NULL DEFAULT 0.4,
    status TEXT NOT NULL DEFAULT 'observed',
    last_session_id TEXT,
    last_observed_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(subject, topic, concept)
);
CREATE INDEX IF NOT EXISTS idx_misconceptions_subject ON learner_misconceptions(subject, status, updated_at);
"""

_V2_MIGRATION_SQL = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS learner_misconceptions (
    id TEXT PRIMARY KEY,
    subject TEXT NOT NULL DEFAULT 'Toán học',
    topic TEXT NOT NULL,
    concept TEXT NOT NULL,
    observed_mistake TEXT NOT NULL,
    evidence TEXT NOT NULL DEFAULT '',
    evidence_count INTEGER NOT NULL DEFAULT 1,
    confidence REAL NOT NULL DEFAULT 0.4,
    status TEXT NOT NULL DEFAULT 'observed',
    last_session_id TEXT,
    last_observed_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(subject, topic, concept)
);
CREATE INDEX IF NOT EXISTS idx_misconceptions_subject ON learner_misconceptions(subject, status, updated_at);
COMMIT;
"""

# Keep the names and defaults used by the original unversioned database.
_LEGACY_COLUMNS = (
    ("sessions", "folder_id", "TEXT"),
    ("transactions", "changed_fields_json", "TEXT"),
    ("exercises", "student_method", "TEXT NOT NULL DEFAULT ''"),
)


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _backup_database(conn: sqlite3.Connection, path: Path, label: str = "before-v1") -> Path:
    backup_path = path.with_name(f"{path.name}.{label}-{uuid4().hex}.backup")
    try:
        with closing(sqlite3.connect(backup_path)) as backup:
            conn.backup(backup)
            result = backup.execute("PRAGMA integrity_check").fetchall()
            if result != [("ok",)]:
                raise sqlite3.DatabaseError("Backup failed SQLite integrity_check")
    except BaseException:
        backup_path.unlink(missing_ok=True)
        raise
    return backup_path


def initialize_schema(conn: sqlite3.Connection, path: Path) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == SCHEMA_VERSION:
        return
    if version == 1:
        _backup_database(conn, path, label="before-v2")
        conn.executescript(_V2_MIGRATION_SQL)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        return
    if version != 0:
        raise sqlite3.DatabaseError(f"Unsupported database schema version {version}")

    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if any(table in tables and column not in _columns(conn, table) for table, column, _ in _LEGACY_COLUMNS):
        _backup_database(conn, path, label="before-v1")

    conn.executescript(_SCHEMA_SQL)
    for table, column, definition in _LEGACY_COLUMNS:
        if column not in _columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
