"""SQLite persistence layer with WAL mode, author-scoped undo transactions, and replay timeline."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .models import (
    AuthorType,
    BBox,
    BoardElement,
    BoardEvent,
    ElementCreate,
    ElementPatch,
    FolderInfo,
    PageInfo,
    QuestionCreate,
    QuestionRecord,
    SessionInfo,
    Viewport,
    new_id,
    utc_now_iso,
)

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = WORKSPACE_ROOT / "data"
DB_PATH = DATA_DIR / "whiteboard.db"
UPLOADS_DIR = DATA_DIR / "uploads"
SCREENSHOTS_DIR = DATA_DIR / "screenshots"
EXPORTS_DIR = DATA_DIR / "exports"


def ensure_data_dirs() -> None:
    for d in (DATA_DIR, UPLOADS_DIR, SCREENSHOTS_DIR, EXPORTS_DIR):
        d.mkdir(parents=True, exist_ok=True)


from .db_learning import LearningRepoMixin
from .db_lectures import LectureRepoMixin


class WhiteboardDB(LectureRepoMixin, LearningRepoMixin):
    def __init__(self, db_path: Path = DB_PATH) -> None:
        ensure_data_dirs()
        self.db_path = db_path
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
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
                """
            )
            try:
                conn.execute("ALTER TABLE sessions ADD COLUMN folder_id TEXT")
            except sqlite3.OperationalError:
                pass
            try:
                conn.execute("ALTER TABLE transactions ADD COLUMN changed_fields_json TEXT")
            except sqlite3.OperationalError:
                pass
            exercise_columns = {row[1] for row in conn.execute("PRAGMA table_info(exercises)")}
            if "student_method" not in exercise_columns:
                conn.execute("ALTER TABLE exercises ADD COLUMN student_method TEXT NOT NULL DEFAULT ''")
            conn.commit()

    # ------------------------------------------------------------------
    # Sessions & Pages
    # ------------------------------------------------------------------
    def _row_to_folder(self, row: sqlite3.Row) -> FolderInfo:
        return FolderInfo(
            id=row["id"],
            name=row["name"],
            parentId=row["parent_id"],
            color=row["color"],
            sortOrder=row["sort_order"],
            createdAt=row["created_at"],
            updatedAt=row["updated_at"],
        )

    def _row_to_session(self, row: sqlite3.Row) -> SessionInfo:
        sel_box = json.loads(row["selection_box_json"]) if row["selection_box_json"] else None
        folder_id = row["folder_id"] if "folder_id" in row.keys() else None  # noqa: SIM118 - sqlite3.Row __contains__ checks values
        return SessionInfo(
            id=row["id"],
            title=row["title"],
            subject=row["subject"],
            folderId=folder_id,
            activePageId=row["active_page_id"],
            viewport=Viewport(**json.loads(row["viewport_json"])),
            selectionIds=json.loads(row["selection_ids_json"]),
            selectionBox=BBox(**sel_box) if sel_box else None,
            theme=row["theme"],
            createdAt=row["created_at"],
            updatedAt=row["updated_at"],
        )

    def _row_to_page(self, row: sqlite3.Row) -> PageInfo:
        return PageInfo(
            id=row["id"],
            sessionId=row["session_id"],
            title=row["title"],
            indexOrder=row["index_order"],
            background=row["background"],
            documentId=row["document_id"],
            documentPage=row["document_page"],
            createdAt=row["created_at"],
        )

    def ensure_default_session(self) -> SessionInfo:
        return self.latest_session() or self.create_session(title="Bảng mới", subject="Tổng hợp")

    def latest_session(self) -> SessionInfo | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM sessions ORDER BY updated_at DESC LIMIT 1").fetchone()
            return self._row_to_session(row) if row else None

    def list_sessions(self) -> list[SessionInfo]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM sessions ORDER BY updated_at DESC").fetchall()
            return [self._row_to_session(r) for r in rows]

    def get_session(self, session_id: str | None = None) -> SessionInfo:
        if not session_id:
            return self.ensure_default_session()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if not row:
                raise KeyError(f"Session not found: {session_id}")
            return self._row_to_session(row)

    def create_session(
        self, title: str = "Phiên học mới", subject: str = "Toán học", folder_id: str | None = None,
        *, organize: bool = False,
    ) -> SessionInfo:
        now = utc_now_iso()
        sess_id = new_id("sess")
        page_id = new_id("page")
        viewport = Viewport().model_dump()
        with self._lock, self._connect() as conn:
            if organize and not folder_id:
                conn.execute("BEGIN IMMEDIATE")
                folder_id = self._get_or_create_subject_folder_tx(conn, subject, title, now)
            conn.execute(
                """
                INSERT INTO sessions (id, title, subject, folder_id, active_page_id, viewport_json, theme, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'light', ?, ?)
                """,
                (sess_id, title, subject, folder_id, page_id, json.dumps(viewport), now, now),
            )
            conn.execute(
                """
                INSERT INTO pages (id, session_id, title, index_order, background, created_at)
                VALUES (?, ?, 'Trang 1', 0, 'grid', ?)
                """,
                (page_id, sess_id, now),
            )
            self._append_event_tx(conn, sess_id, page_id, "system", "session_created", None, None, {"title": title})
            conn.commit()
        return self.get_session(sess_id)

    @staticmethod
    def _get_or_create_subject_folder_tx(conn: sqlite3.Connection, subject: str, title: str, now: str) -> str:
        folders = conn.execute("SELECT * FROM folders ORDER BY sort_order, created_at").fetchall()
        matches = [folder for folder in folders if folder["name"].strip().casefold() == subject.casefold()]
        root = next((folder for folder in matches if not folder["parent_id"]), None)
        subject_folder = root or (matches[0] if len(matches) == 1 else None)
        if subject_folder:
            folder_id = subject_folder["id"]
            topic = next((folder for folder in folders if folder["parent_id"] == folder_id
                          and folder["name"].strip().casefold() == title.casefold()), None)
            return topic["id"] if topic else folder_id
        folder_id = new_id("fld")
        sort_order = sum(folder["parent_id"] is None for folder in folders)
        conn.execute(
            "INSERT INTO folders (id, name, parent_id, color, sort_order, created_at, updated_at) VALUES (?, ?, NULL, ?, ?, ?, ?)",
            (folder_id, subject, "#2563eb", sort_order, now, now),
        )
        return folder_id

    def get_folder_path(self, folder_id: str | None) -> list[str]:
        return self._folder_path(folder_id, {folder.id: folder for folder in self.list_folders()}) if folder_id else []

    @staticmethod
    def _folder_path(folder_id: str | None, folders: dict[str, FolderInfo]) -> list[str]:
        path = []
        seen = set()
        while folder_id in folders and folder_id not in seen:
            seen.add(folder_id)
            folder = folders[folder_id]
            path.append(folder.name)
            folder_id = folder.parentId
        return path[::-1]

    def lesson_folder_paths(self, limit: int = 24) -> list[dict[str, str]]:
        folders = {folder.id: folder for folder in self.list_folders()}
        return [{"id": folder_id, "path": " / ".join(self._folder_path(folder_id, folders))[:240]}
                for folder_id in list(folders)[:limit]]

    def organize_lesson_session(
        self, session_id: str, subject: str, title: str, *, original_folder_id: str | None, folder_id: str | None,
    ) -> SessionInfo | None:
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT folder_id FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if not row or row["folder_id"] != original_folder_id:
                return None
            if folder_id and not conn.execute("SELECT 1 FROM folders WHERE id = ?", (folder_id,)).fetchone():
                folder_id = None
            destination = folder_id or self._get_or_create_subject_folder_tx(conn, subject, title, utc_now_iso())
            conn.execute("UPDATE sessions SET folder_id = ?, subject = ?, updated_at = ? WHERE id = ?",
                         (destination, subject, utc_now_iso(), session_id))
            conn.commit()
        return self.get_session(session_id)

    def rename_generated_board(self, session_id: str, original_title: str, title: str) -> SessionInfo | None:
        with self._lock, self._connect() as conn:
            changed = conn.execute(
                "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ? AND title = ?",
                (title, utc_now_iso(), session_id, original_title),
            ).rowcount
        return self.get_session(session_id) if changed else None

    def update_session(
        self,
        session_id: str,
        *,
        title: str | None = None,
        subject: str | None = None,
        folder_id: str | None = None,
        set_folder_id: bool = False,
        active_page_id: str | None = None,
        viewport: Viewport | None = None,
        selection_ids: list[str] | None = None,
        selection_box: BBox | None = None,
        clear_selection_box: bool = False,
        theme: str | None = None,
    ) -> SessionInfo:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if not row:
                raise KeyError(f"Session not found: {session_id}")
            if active_page_id is not None and not conn.execute(
                "SELECT 1 FROM pages WHERE id = ? AND session_id = ?", (active_page_id, session_id),
            ).fetchone():
                raise KeyError(f"Page not found: {active_page_id}")
            new_title = title if title is not None else row["title"]
            new_subject = subject if subject is not None else row["subject"]
            new_folder = folder_id if set_folder_id else (row["folder_id"] if "folder_id" in row.keys() else None)  # noqa: SIM118 - sqlite3.Row __contains__ checks values
            new_page = active_page_id if active_page_id is not None else row["active_page_id"]
            new_vp = json.dumps(viewport.model_dump()) if viewport is not None else row["viewport_json"]
            new_sel = json.dumps(selection_ids) if selection_ids is not None else row["selection_ids_json"]
            if clear_selection_box:
                new_box = None
            elif selection_box is not None:
                new_box = json.dumps(selection_box.model_dump())
            else:
                new_box = row["selection_box_json"]
            new_theme = theme if theme in ("light", "dark") else row["theme"]

            conn.execute(
                """
                UPDATE sessions
                SET title=?, subject=?, folder_id=?, active_page_id=?, viewport_json=?,
                    selection_ids_json=?, selection_box_json=?, theme=?, updated_at=?
                WHERE id=?
                """,
                (new_title, new_subject, new_folder, new_page, new_vp, new_sel, new_box, new_theme, now, session_id),
            )
            conn.commit()
        return self.get_session(session_id)

    # ------------------------------------------------------------------
    # Nested Folders (arbitrary depth)
    # ------------------------------------------------------------------
    def list_folders(self) -> list[FolderInfo]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM folders ORDER BY sort_order ASC, created_at ASC"
            ).fetchall()
            return [self._row_to_folder(r) for r in rows]

    def get_folder(self, folder_id: str) -> FolderInfo:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM folders WHERE id = ?", (folder_id,)).fetchone()
            if not row:
                raise KeyError(f"Folder not found: {folder_id}")
            return self._row_to_folder(row)

    def create_folder(self, name: str, parent_id: str | None = None, color: str = "#2563eb") -> FolderInfo:
        now = utc_now_iso()
        fid = new_id("fld")
        with self._lock, self._connect() as conn:
            if parent_id:
                parent = conn.execute("SELECT id FROM folders WHERE id = ?", (parent_id,)).fetchone()
                if not parent:
                    raise KeyError(f"Parent folder not found: {parent_id}")
            cnt = conn.execute(
                "SELECT COUNT(*) FROM folders WHERE parent_id IS ?",
                (parent_id,),
            ).fetchone()[0]
            conn.execute(
                """
                INSERT INTO folders (id, name, parent_id, color, sort_order, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (fid, name.strip() or "Thư mục mới", parent_id, color, cnt, now, now),
            )
            conn.commit()
        return self.get_folder(fid)

    def update_folder(
        self,
        folder_id: str,
        *,
        name: str | None = None,
        color: str | None = None,
        parent_id: str | None = None,
        set_parent_id: bool = False,
        sort_order: int | None = None,
    ) -> FolderInfo:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM folders WHERE id = ?", (folder_id,)).fetchone()
            if not row:
                raise KeyError(f"Folder not found: {folder_id}")
            new_parent = row["parent_id"]
            if set_parent_id:
                if parent_id == folder_id:
                    raise ValueError("Cannot move folder into itself")
                # Prevent circular nesting
                cur_id = parent_id
                seen: set[str] = {folder_id}
                while cur_id:
                    if cur_id in seen:
                        raise ValueError("Cannot move folder into its own descendant")
                    seen.add(cur_id)
                    pr = conn.execute("SELECT parent_id FROM folders WHERE id = ?", (cur_id,)).fetchone()
                    if not pr:
                        raise KeyError(f"Target parent folder not found: {cur_id}")
                    cur_id = pr["parent_id"]
                new_parent = parent_id
            new_name = name.strip() if name is not None and name.strip() else row["name"]
            new_color = color if color is not None else row["color"]
            new_order = sort_order if sort_order is not None else row["sort_order"]
            conn.execute(
                """
                UPDATE folders SET name=?, parent_id=?, color=?, sort_order=?, updated_at=?
                WHERE id=?
                """,
                (new_name, new_parent, new_color, new_order, now, folder_id),
            )
            conn.commit()
        return self.get_folder(folder_id)

    def delete_folder(self, folder_id: str) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT parent_id FROM folders WHERE id = ?", (folder_id,)).fetchone()
            if not row:
                return False
            parent_id = row["parent_id"]
            # Reparent child folders and sessions so nothing is silently lost
            conn.execute("UPDATE folders SET parent_id = ? WHERE parent_id = ?", (parent_id, folder_id))
            conn.execute("UPDATE sessions SET folder_id = ? WHERE folder_id = ?", (parent_id, folder_id))
            conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
            conn.commit()
            return True

    def list_pages(self, session_id: str) -> list[PageInfo]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM pages WHERE session_id = ? ORDER BY index_order ASC, created_at ASC",
                (session_id,),
            ).fetchall()
            return [self._row_to_page(r) for r in rows]

    def create_page(
        self,
        session_id: str,
        title: str | None = None,
        background: str = "grid",
        document_id: str | None = None,
        document_page: int | None = None,
        activate: bool = True,
    ) -> PageInfo:
        now = utc_now_iso()
        page_id = new_id("page")
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT title FROM pages WHERE session_id = ?", (session_id,)).fetchall()
            cnt = len(existing)
            taken = {row["title"] for row in existing}
            number = cnt + 1
            while f"Trang {number}" in taken:
                number += 1
            page_title = title or f"Trang {number}"
            conn.execute(
                """
                INSERT INTO pages (id, session_id, title, index_order, background, document_id, document_page, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (page_id, session_id, page_title, cnt, background, document_id, document_page, now),
            )
            if activate:
                conn.execute("UPDATE sessions SET active_page_id=?, updated_at=? WHERE id=?", (page_id, now, session_id))
            self._append_event_tx(conn, session_id, page_id, "system", "page_created", None, None, {"title": page_title})
            conn.commit()
            row = conn.execute("SELECT * FROM pages WHERE id = ?", (page_id,)).fetchone()
            return self._row_to_page(row)

    def update_page(
        self, page_id: str, *, title: str | None = None, background: str | None = None, session_id: str | None = None,
    ) -> PageInfo:
        if background is not None and background not in {"grid", "dotted", "ruled", "blank"}:
            raise ValueError("Kiểu nền trang không hợp lệ.")
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM pages WHERE id = ?", (page_id,)).fetchone()
            if not row or (session_id is not None and row["session_id"] != session_id):
                raise KeyError(f"Page not found: {page_id}")
            conn.execute(
                "UPDATE pages SET title=?, background=? WHERE id=?",
                (title or row["title"], background or row["background"], page_id),
            )
            conn.commit()
            return self._row_to_page(conn.execute("SELECT * FROM pages WHERE id = ?", (page_id,)).fetchone())

    def delete_page(self, session_id: str, page_id: str) -> str:
        """Remove a page and return the nearest surviving page."""
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                "SELECT id FROM pages WHERE session_id = ? ORDER BY index_order, created_at, id", (session_id,),
            ).fetchall()
            page_ids = [row["id"] for row in rows]
            if page_id not in page_ids:
                raise KeyError(f"Page not found: {page_id}")
            if len(page_ids) == 1:
                raise ValueError("Bài học cần giữ ít nhất một trang.")
            if conn.execute(
                "SELECT 1 FROM pending_prompts WHERE page_id = ? AND status = 'waiting'", (page_id,),
            ).fetchone():
                raise ValueError("Hãy trả lời hoặc hủy câu hỏi đang chờ trên trang này trước khi xóa.")
            index = page_ids.index(page_id)
            page_ids.pop(index)
            fallback = page_ids[min(index, len(page_ids) - 1)]
            removed_ids = {row["id"] for row in conn.execute("SELECT id FROM elements WHERE page_id = ?", (page_id,))}
            conn.execute("DELETE FROM lectures WHERE page_id = ?", (page_id,))
            self._prune_deleted_page_links(conn, session_id, removed_ids)
            for table in ("events", "transactions", "questions", "pending_prompts"):
                conn.execute(f"DELETE FROM {table} WHERE page_id = ?", (page_id,))
            conn.execute("DELETE FROM pages WHERE id = ?", (page_id,))
            conn.executemany("UPDATE pages SET index_order = ? WHERE id = ?", enumerate(page_ids))
            now = utc_now_iso()
            conn.execute(
                """UPDATE sessions SET active_page_id = ?, selection_ids_json = '[]', selection_box_json = NULL,
                   viewport_json = ?, updated_at = ? WHERE id = ? AND active_page_id = ?""",
                (fallback, Viewport().model_dump_json(), now, session_id, page_id),
            )
            return fallback

    # ------------------------------------------------------------------
    # Elements & Transactions
    # ------------------------------------------------------------------
    _TRACKED_ELEMENT_FIELDS = (
        "x",
        "y",
        "width",
        "height",
        "rotation",
        "zIndex",
        "content",
        "mathSource",
        "shapeType",
        "points",
        "style",
        "meta",
        "locked",
        "hidden",
        "parentId",
        "relatedElementIds",
    )

    @classmethod
    def _compute_changed_fields(cls, before: dict[str, Any] | None, after: dict[str, Any] | None) -> list[str]:
        b = before or {}
        a = after or {}
        return [k for k in cls._TRACKED_ELEMENT_FIELDS if b.get(k) != a.get(k)]

    def _invalidate_redo_branch(
        self,
        conn: sqlite3.Connection,
        session_id: str,
        page_id: str,
        author: AuthorType | None = None,
        element_ids: list[str] | None = None,
    ) -> int:
        deleted = 0
        if author:
            cur = conn.execute(
                "DELETE FROM transactions WHERE session_id = ? AND page_id = ? AND author = ? AND undone = 1",
                (session_id, page_id, author),
            )
            deleted += cur.rowcount or 0
        else:
            cur = conn.execute(
                "DELETE FROM transactions WHERE session_id = ? AND page_id = ? AND undone = 1",
                (session_id, page_id),
            )
            deleted += cur.rowcount or 0

        if element_ids:
            target_set = set(element_ids)
            rows = conn.execute(
                "SELECT id, snapshot_json FROM transactions WHERE session_id = ? AND page_id = ? AND undone = 1",
                (session_id, page_id),
            ).fetchall()
            to_delete: list[str] = []
            for r in rows:
                try:
                    snap = json.loads(r["snapshot_json"] or "[]")
                except json.JSONDecodeError:
                    continue
                if any(entry.get("id") in target_set for entry in snap if isinstance(entry, dict)):
                    to_delete.append(r["id"])
            if to_delete:
                placeholders = ",".join("?" for _ in to_delete)
                cur = conn.execute(f"DELETE FROM transactions WHERE id IN ({placeholders})", to_delete)
                deleted += cur.rowcount or 0
        return deleted

    def _next_revision(self, row: sqlite3.Row, data: dict[str, Any]) -> int:
        col_rev = int(row["revision"] or 0) if "revision" in row.keys() else 0  # noqa: SIM118 - sqlite3.Row __contains__ checks values
        data_rev = int(data.get("revision", 0) or 0)
        return max(col_rev, data_rev) + 1

    def _row_to_element(self, row: sqlite3.Row) -> BoardElement:
        data = json.loads(row["data_json"])
        return BoardElement(**data)

    def get_elements(self, page_id: str, include_deleted: bool = False) -> list[BoardElement]:
        with self._lock, self._connect() as conn:
            if include_deleted:
                rows = conn.execute("SELECT * FROM elements WHERE page_id = ? ORDER BY z_index ASC", (page_id,)).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM elements WHERE page_id = ? AND deleted = 0 ORDER BY z_index ASC",
                    (page_id,),
                ).fetchall()
            return [self._row_to_element(r) for r in rows]

    def get_element(self, element_id: str) -> BoardElement | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM elements WHERE id = ?", (element_id,)).fetchone()
            return self._row_to_element(row) if row else None

    def get_visible_elements_by_ids(
        self, session_id: str, ids: list[str], page_id: str | None = None,
    ) -> list[BoardElement]:
        """Read live selected or related elements without loading the page."""
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"""SELECT * FROM elements WHERE id IN ({placeholders}) AND session_id = ?
                    AND deleted = 0 AND (? IS NULL OR page_id = ?) ORDER BY z_index ASC""",
                (*ids, session_id, page_id, page_id),
            ).fetchall()
        return [element for row in rows if not (element := self._row_to_element(row)).hidden]

    def _next_z(self, conn: sqlite3.Connection, page_id: str) -> int:
        val = conn.execute("SELECT MAX(z_index) FROM elements WHERE page_id = ?", (page_id,)).fetchone()[0]
        return int(val or 0) + 1

    def _append_event_tx(
        self,
        conn: sqlite3.Connection,
        session_id: str,
        page_id: str,
        author: AuthorType,
        event_type: str,
        transaction_id: str | None,
        element_id: str | None,
        payload: dict[str, Any],
    ) -> int:
        cur = conn.execute(
            """
            INSERT INTO events (session_id, page_id, author, event_type, transaction_id, element_id, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, page_id, author, event_type, transaction_id, element_id, json.dumps(payload, ensure_ascii=False), utc_now_iso()),
        )
        return int(cur.lastrowid)

    def add_element(
        self,
        session_id: str,
        page_id: str,
        payload: ElementCreate,
        transaction_id: str | None = None,
        record_transaction: bool = True,
    ) -> BoardElement:
        now = utc_now_iso()
        tx_id = transaction_id or (new_id("tx") if record_transaction else None)
        with self._lock, self._connect() as conn:
            el_id = payload.id or new_id("el")
            z = payload.zIndex if payload.zIndex is not None else self._next_z(conn, page_id)
            el = BoardElement(
                id=el_id,
                pageId=page_id,
                sessionId=session_id,
                type=payload.type,
                author=payload.author,
                x=payload.x,
                y=payload.y,
                width=payload.width,
                height=payload.height,
                rotation=payload.rotation,
                zIndex=z,
                content=payload.content,
                mathSource=payload.mathSource,
                shapeType=payload.shapeType,
                points=payload.points,
                style=payload.style,
                meta=payload.meta,
                parentId=payload.parentId,
                relatedElementIds=payload.relatedElementIds,
                locked=payload.locked,
                hidden=payload.hidden,
                revision=1,
                transactionId=tx_id,
                createdAt=now,
                updatedAt=now,
            )
            snapshot = [{"id": el.id, "before": None, "beforeDeleted": True, "after": el.model_dump(), "afterDeleted": False, "changedFields": list(self._TRACKED_ELEMENT_FIELDS)}]
            conn.execute(
                """
                INSERT INTO elements (id, session_id, page_id, type, author, z_index, data_json, revision, transaction_id, deleted, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, 0, ?, ?)
                """,
                (el.id, session_id, page_id, el.type, el.author, el.zIndex, json.dumps(el.model_dump(), ensure_ascii=False), tx_id, now, now),
            )
            if record_transaction and tx_id:
                self._invalidate_redo_branch(conn, session_id, page_id, el.author, [el.id])
                conn.execute(
                    """
                    INSERT INTO transactions (id, session_id, page_id, author, label, snapshot_json, changed_fields_json, undone, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        tx_id,
                        session_id,
                        page_id,
                        el.author,
                        f"add:{el.type}",
                        json.dumps(snapshot, ensure_ascii=False),
                        json.dumps({el.id: list(self._TRACKED_ELEMENT_FIELDS)}, ensure_ascii=False),
                        now,
                    ),
                )
            conn.execute("UPDATE sessions SET updated_at=? WHERE id=?", (now, session_id))
            self._append_event_tx(conn, session_id, page_id, el.author, "element_added", tx_id, el.id, el.model_dump())
            conn.commit()
            return el

    def update_element(
        self,
        element_id: str,
        patch: ElementPatch,
        author: AuthorType = "student",
        transaction_id: str | None = None,
        record_transaction: bool = True,
    ) -> BoardElement:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM elements WHERE id = ? AND deleted = 0", (element_id,)).fetchone()
            if not row:
                raise KeyError(f"Element not found: {element_id}")
            before = json.loads(row["data_json"])
            updated = dict(before)
            patch_dict = patch.model_dump(exclude_none=True)
            for k, v in patch_dict.items():
                if k == "style" and isinstance(v, dict):
                    merged = dict(updated.get("style") or {})
                    merged.update(v)
                    updated["style"] = merged
                elif k == "meta" and isinstance(v, dict):
                    merged = dict(updated.get("meta") or {})
                    merged.update(v)
                    updated["meta"] = merged
                else:
                    updated[k] = v
            updated["revision"] = self._next_revision(row, before)
            updated["updatedAt"] = now
            tx_id = transaction_id or (new_id("tx") if record_transaction else None)
            if tx_id:
                updated["transactionId"] = tx_id
            el = BoardElement(**updated)
            after_dump = el.model_dump()
            changed_fields = self._compute_changed_fields(before, after_dump)

            conn.execute(
                """
                UPDATE elements SET z_index=?, data_json=?, revision=?, transaction_id=?, updated_at=?
                WHERE id=?
                """,
                (el.zIndex, json.dumps(after_dump, ensure_ascii=False), el.revision, tx_id, now, element_id),
            )
            if record_transaction and tx_id:
                self._invalidate_redo_branch(conn, el.sessionId, el.pageId, author, [el.id])
                snapshot = [{"id": el.id, "before": before, "beforeDeleted": False, "after": after_dump, "afterDeleted": False, "changedFields": changed_fields}]
                conn.execute(
                    """
                    INSERT INTO transactions (id, session_id, page_id, author, label, snapshot_json, changed_fields_json, undone, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        tx_id,
                        el.sessionId,
                        el.pageId,
                        author,
                        f"update:{el.type}",
                        json.dumps(snapshot, ensure_ascii=False),
                        json.dumps({el.id: changed_fields}, ensure_ascii=False),
                        now,
                    ),
                )
            conn.execute("UPDATE sessions SET updated_at=? WHERE id=?", (now, el.sessionId))
            self._append_event_tx(conn, el.sessionId, el.pageId, author, "element_updated", tx_id, el.id, {"id": el.id, "patch": patch_dict})
            conn.commit()
            return el

    def delete_element(
        self,
        element_id: str,
        author: AuthorType = "student",
        transaction_id: str | None = None,
        record_transaction: bool = True,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM elements WHERE id = ? AND deleted = 0", (element_id,)).fetchone()
            if not row:
                raise KeyError(f"Element not found: {element_id}")
            before = json.loads(row["data_json"])
            new_rev = self._next_revision(row, before)
            tx_id = transaction_id or (new_id("tx") if record_transaction else None)
            after = dict(before)
            after["revision"] = new_rev
            after["updatedAt"] = now
            if tx_id:
                after["transactionId"] = tx_id
            conn.execute(
                "UPDATE elements SET deleted=1, revision=?, data_json=?, updated_at=?, transaction_id=? WHERE id=?",
                (new_rev, json.dumps(after, ensure_ascii=False), now, tx_id, element_id),
            )
            if record_transaction and tx_id:
                self._invalidate_redo_branch(conn, row["session_id"], row["page_id"], author, [element_id])
                snapshot = [{"id": element_id, "before": before, "beforeDeleted": False, "after": after, "afterDeleted": True, "changedFields": ["__deleted__"]}]
                conn.execute(
                    """
                    INSERT INTO transactions (id, session_id, page_id, author, label, snapshot_json, changed_fields_json, undone, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        tx_id,
                        row["session_id"],
                        row["page_id"],
                        author,
                        "delete",
                        json.dumps(snapshot, ensure_ascii=False),
                        json.dumps({element_id: ["__deleted__"]}, ensure_ascii=False),
                        now,
                    ),
                )
            conn.execute("UPDATE sessions SET updated_at=? WHERE id=?", (now, row["session_id"]))
            self._append_event_tx(conn, row["session_id"], row["page_id"], author, "element_deleted", tx_id, element_id, {"id": element_id})
            conn.commit()
            return {"id": element_id, "sessionId": row["session_id"], "pageId": row["page_id"], "deleted": True}

    def record_transaction(
        self,
        tx_id: str,
        session_id: str,
        page_id: str,
        author: AuthorType,
        label: str,
        snapshot: list[dict[str, Any]],
    ) -> None:
        if not snapshot:
            return
        el_ids: list[str] = []
        changed_map: dict[str, list[str]] = {}
        enriched_snapshot: list[dict[str, Any]] = []
        for entry in snapshot:
            el_id = entry.get("id")
            if el_id:
                el_ids.append(el_id)
            item = dict(entry)
            if "changedFields" not in item:
                if item.get("beforeDeleted") or item.get("before") is None:
                    cf = list(self._TRACKED_ELEMENT_FIELDS)
                elif item.get("afterDeleted"):
                    cf = ["__deleted__"]
                else:
                    cf = self._compute_changed_fields(item.get("before"), item.get("after"))
                item["changedFields"] = cf
            if el_id:
                changed_map[el_id] = item["changedFields"]
            enriched_snapshot.append(item)

        with self._lock, self._connect() as conn:
            self._invalidate_redo_branch(conn, session_id, page_id, author, el_ids)
            conn.execute(
                """
                INSERT OR REPLACE INTO transactions (id, session_id, page_id, author, label, snapshot_json, changed_fields_json, undone, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    tx_id,
                    session_id,
                    page_id,
                    author,
                    label,
                    json.dumps(enriched_snapshot, ensure_ascii=False),
                    json.dumps(changed_map, ensure_ascii=False),
                    utc_now_iso(),
                ),
            )
            conn.commit()

    def apply_batch_atomic(
        self,
        session_id: str,
        page_id: str,
        actions: list[Any],
        *,
        author: AuthorType = "agent",
        label: str = "Agent action",
        transaction_id: str | None = None,
        fail_on_missing: bool = True,
    ) -> dict[str, Any]:
        """Apply a batch of board actions inside one atomic SQLite transaction."""
        tx_id = transaction_id or new_id("tx")
        now = utc_now_iso()
        with self._lock:
            conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None, check_same_thread=False)
            try:
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA foreign_keys=ON;")
                conn.execute("BEGIN IMMEDIATE")

                existing = conn.execute("SELECT id FROM transactions WHERE id = ?", (tx_id,)).fetchone()
                if existing:
                    conn.execute("COMMIT")
                    return {
                        "ok": True,
                        "deduplicated": True,
                        "transactionId": tx_id,
                        "pageId": page_id,
                        "results": [],
                        "events": [],
                    }

                results: list[dict[str, Any]] = []
                broadcast_events: list[dict[str, Any]] = []
                snapshot: list[dict[str, Any]] = []
                changed_map: dict[str, list[str]] = {}
                touched_ids: list[str] = []

                for raw_act in actions:
                    act = raw_act.model_dump() if hasattr(raw_act, "model_dump") else dict(raw_act)
                    op = act.get("op")
                    act_author: AuthorType = act.get("author") or author

                    if op == "add":
                        raw_el = act.get("element")
                        if raw_el is None:
                            raise ValueError("Batch action 'add' requires 'element'")
                        el_payload = ElementCreate(**raw_el) if isinstance(raw_el, dict) else raw_el
                        target_page = el_payload.pageId or page_id
                        el_id = el_payload.id or new_id("el")
                        z = el_payload.zIndex if el_payload.zIndex is not None else self._next_z(conn, target_page)
                        el = BoardElement(
                            id=el_id,
                            pageId=target_page,
                            sessionId=session_id,
                            type=el_payload.type,
                            author=el_payload.author or act_author,
                            x=el_payload.x,
                            y=el_payload.y,
                            width=el_payload.width,
                            height=el_payload.height,
                            rotation=el_payload.rotation,
                            zIndex=z,
                            content=el_payload.content,
                            mathSource=el_payload.mathSource,
                            shapeType=el_payload.shapeType,
                            points=el_payload.points,
                            style=el_payload.style,
                            meta=el_payload.meta,
                            parentId=el_payload.parentId,
                            relatedElementIds=el_payload.relatedElementIds,
                            locked=el_payload.locked,
                            hidden=el_payload.hidden,
                            revision=1,
                            transactionId=tx_id,
                            createdAt=now,
                            updatedAt=now,
                        )
                        el_dump = el.model_dump()
                        conn.execute(
                            """
                            INSERT INTO elements (id, session_id, page_id, type, author, z_index, data_json, revision, transaction_id, deleted, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, 0, ?, ?)
                            """,
                            (el.id, session_id, target_page, el.type, el.author, el.zIndex, json.dumps(el_dump, ensure_ascii=False), tx_id, now, now),
                        )
                        cf = list(self._TRACKED_ELEMENT_FIELDS)
                        snapshot.append({"id": el.id, "before": None, "beforeDeleted": True, "after": el_dump, "afterDeleted": False, "changedFields": cf})
                        changed_map[el.id] = cf
                        touched_ids.append(el.id)
                        self._append_event_tx(conn, session_id, target_page, el.author, "element_added", tx_id, el.id, el_dump)
                        results.append({"op": "add", "id": el.id, "ok": True, "element": el_dump})
                        broadcast_events.append({"type": "element_added", "pageId": target_page, "element": el_dump})

                    elif op in ("update", "move"):
                        target_id = act.get("id")
                        if not target_id:
                            raise ValueError(f"Batch action '{op}' requires 'id'")
                        row = conn.execute("SELECT * FROM elements WHERE id = ? AND session_id = ? AND deleted = 0", (target_id, session_id)).fetchone()
                        if not row:
                            if fail_on_missing:
                                raise KeyError(f"Element not found: {target_id}")
                            results.append({"op": op, "id": target_id, "ok": False, "skipped": True})
                            continue
                        if act.get("expectedRevision") is not None and row["revision"] != act["expectedRevision"]:
                            raise ValueError(f"Element changed during layout: {target_id}")
                        before = json.loads(row["data_json"])
                        updated = dict(before)
                        raw_patch = act.get("patch")
                        patch_dict: dict[str, Any] = {}
                        if isinstance(raw_patch, ElementPatch):
                            patch_dict.update(raw_patch.model_dump(exclude_none=True))
                        elif isinstance(raw_patch, dict):
                            patch_dict.update({k: v for k, v in raw_patch.items() if v is not None})
                        if op == "move":
                            for k in ("x", "y", "width", "height"):
                                if act.get(k) is not None:
                                    patch_dict[k] = act[k]
                        for k, v in patch_dict.items():
                            if k == "style" and isinstance(v, dict):
                                merged = dict(updated.get("style") or {})
                                merged.update(v)
                                updated["style"] = merged
                            elif k == "meta" and isinstance(v, dict):
                                merged = dict(updated.get("meta") or {})
                                merged.update(v)
                                updated["meta"] = merged
                            else:
                                updated[k] = v
                        updated["revision"] = self._next_revision(row, before)
                        updated["updatedAt"] = now
                        updated["transactionId"] = tx_id
                        el = BoardElement(**updated)
                        after_dump = el.model_dump()
                        cf = self._compute_changed_fields(before, after_dump)
                        conn.execute(
                            "UPDATE elements SET z_index=?, data_json=?, revision=?, transaction_id=?, updated_at=? WHERE id=?",
                            (el.zIndex, json.dumps(after_dump, ensure_ascii=False), el.revision, tx_id, now, target_id),
                        )
                        snapshot.append({"id": target_id, "before": before, "beforeDeleted": False, "after": after_dump, "afterDeleted": False, "changedFields": cf})
                        changed_map[target_id] = list(dict.fromkeys([*changed_map.get(target_id, []), *cf]))
                        touched_ids.append(target_id)
                        self._append_event_tx(conn, session_id, el.pageId, act_author, "element_updated", tx_id, target_id, {"id": target_id, "patch": patch_dict})
                        results.append({"op": op, "id": target_id, "ok": True, "element": after_dump})
                        broadcast_events.append({"type": "element_updated", "pageId": el.pageId, "element": after_dump})

                    elif op == "delete":
                        target_id = act.get("id")
                        if not target_id:
                            raise ValueError("Batch action 'delete' requires 'id'")
                        row = conn.execute("SELECT * FROM elements WHERE id = ? AND session_id = ? AND deleted = 0", (target_id, session_id)).fetchone()
                        if not row:
                            if fail_on_missing:
                                raise KeyError(f"Element not found: {target_id}")
                            results.append({"op": "delete", "id": target_id, "ok": False, "skipped": True})
                            continue
                        before = json.loads(row["data_json"])
                        if act.get("expectedRevision") is not None and row["revision"] != act["expectedRevision"]:
                            raise ValueError(f"Element changed before deletion: {target_id}")
                        new_rev = self._next_revision(row, before)
                        after_dump = dict(before)
                        after_dump["revision"] = new_rev
                        after_dump["updatedAt"] = now
                        after_dump["transactionId"] = tx_id
                        conn.execute(
                            "UPDATE elements SET deleted=1, revision=?, data_json=?, updated_at=?, transaction_id=? WHERE id=?",
                            (new_rev, json.dumps(after_dump, ensure_ascii=False), now, tx_id, target_id),
                        )
                        snapshot.append({"id": target_id, "before": before, "beforeDeleted": False, "after": after_dump, "afterDeleted": True, "changedFields": ["__deleted__"]})
                        changed_map[target_id] = ["__deleted__"]
                        touched_ids.append(target_id)
                        self._append_event_tx(conn, session_id, row["page_id"], act_author, "element_deleted", tx_id, target_id, {"id": target_id})
                        results.append({"op": "delete", "id": target_id, "ok": True})
                        broadcast_events.append({"type": "element_deleted", "pageId": row["page_id"], "elementId": target_id})

                    elif op == "highlight":
                        target_id = act.get("id")
                        hl_payload = {
                            "elementId": target_id,
                            "x": act.get("x"),
                            "y": act.get("y"),
                            "width": act.get("width"),
                            "height": act.get("height"),
                        }
                        self._append_event_tx(conn, session_id, page_id, act_author, "highlight", tx_id, target_id, hl_payload)
                        results.append({"op": "highlight", "id": target_id, "ok": True})
                        broadcast_events.append({"type": "highlight", "pageId": page_id, **hl_payload})

                    elif op == "focus":
                        target_id = act.get("id")
                        focus_payload = {
                            "elementId": target_id,
                            "x": act.get("x"),
                            "y": act.get("y"),
                            "width": act.get("width"),
                            "height": act.get("height"),
                        }
                        self._append_event_tx(conn, session_id, page_id, act_author, "focus", tx_id, target_id, focus_payload)
                        results.append({"op": "focus", "id": target_id, "ok": True})
                        broadcast_events.append({"type": "focus", "pageId": page_id, **focus_payload})

                    elif op == "answer_question":
                        qid = act.get("questionId") or act.get("id")
                        if not qid:
                            raise ValueError("Batch action 'answer_question' requires 'questionId'")
                        qrow = conn.execute("SELECT * FROM questions WHERE id = ? AND session_id = ?", (qid, session_id)).fetchone()
                        if not qrow:
                            if fail_on_missing:
                                raise KeyError(f"Question not found: {qid}")
                            results.append({"op": "answer_question", "questionId": qid, "ok": False, "skipped": True})
                            continue
                        response_text = act.get("response") if act.get("response") is not None else qrow["agent_response"]
                        conn.execute(
                            "UPDATE questions SET status='answered', agent_response=?, updated_at=? WHERE id=?",
                            (response_text, now, qid),
                        )
                        q_updated = self._row_to_question(conn.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone())
                        self._append_event_tx(conn, session_id, qrow["page_id"], act_author, "question_updated", tx_id, qid, {"status": "answered"})
                        results.append({"op": "answer_question", "questionId": qid, "ok": True, "question": q_updated.model_dump()})
                        broadcast_events.append({"type": "question_updated", "pageId": qrow["page_id"], "question": q_updated.model_dump()})

                    else:
                        raise ValueError(f"Unsupported batch op: {op}")

                if snapshot:
                    self._invalidate_redo_branch(conn, session_id, page_id, author, touched_ids)
                    conn.execute(
                        """
                        INSERT INTO transactions (id, session_id, page_id, author, label, snapshot_json, changed_fields_json, undone, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                        """,
                        (
                            tx_id,
                            session_id,
                            page_id,
                            author,
                            label,
                            json.dumps(snapshot, ensure_ascii=False),
                            json.dumps(changed_map, ensure_ascii=False),
                            now,
                        ),
                    )
                conn.execute("UPDATE sessions SET updated_at=? WHERE id=?", (now, session_id))
                conn.execute("COMMIT")
                return {
                    "ok": True,
                    "deduplicated": False,
                    "transactionId": tx_id,
                    "pageId": page_id,
                    "results": results,
                    "events": broadcast_events,
                }
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def undo_last(self, session_id: str, author: AuthorType | None = None, page_id: str | None = None) -> dict[str, Any] | None:
        """Undo the most recent non-undone transaction with conflict-aware per-field rollback."""
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            sql = "SELECT * FROM transactions WHERE session_id = ? AND undone = 0"
            args: list[Any] = [session_id]
            if author:
                sql += " AND author = ?"
                args.append(author)
            if page_id:
                sql += " AND page_id = ?"
                args.append(page_id)
            sql += " ORDER BY rowid DESC LIMIT 1"
            tx = conn.execute(sql, args).fetchone()
            if not tx:
                return None

            tx_rowid = conn.execute("SELECT rowid FROM transactions WHERE id = ?", (tx["id"],)).fetchone()[0]
            later_rows = conn.execute(
                "SELECT snapshot_json FROM transactions WHERE session_id = ? AND page_id = ? AND undone = 0 AND rowid > ?",
                (session_id, tx["page_id"], tx_rowid),
            ).fetchall()
            later_element_ids: set[str] = set()
            for lr in later_rows:
                try:
                    for item in json.loads(lr["snapshot_json"] or "[]"):
                        if isinstance(item, dict) and item.get("id"):
                            later_element_ids.add(item["id"])
                except json.JSONDecodeError:
                    continue

            snapshot = json.loads(tx["snapshot_json"])
            affected_ids: list[str] = []
            conflicts: list[dict[str, Any]] = []
            skipped_ids: list[str] = []

            for entry in reversed(snapshot):
                el_id = entry["id"]
                before = entry.get("before")
                after = entry.get("after")
                before_deleted = bool(entry.get("beforeDeleted"))
                after_deleted = bool(entry.get("afterDeleted"))
                cur_row = conn.execute("SELECT * FROM elements WHERE id = ?", (el_id,)).fetchone()

                if before_deleted or before is None:
                    # Transaction created this element
                    if el_id in later_element_ids:
                        conflicts.append({"elementId": el_id, "field": "__element__", "reason": "modified_by_later_transaction"})
                        skipped_ids.append(el_id)
                        continue
                    if cur_row and int(cur_row["deleted"]) == 0:
                        cur_data = json.loads(cur_row["data_json"])
                        new_rev = self._next_revision(cur_row, cur_data)
                        cur_data["revision"] = new_rev
                        cur_data["updatedAt"] = now
                        cur_data["transactionId"] = tx["id"]
                        conn.execute(
                            "UPDATE elements SET deleted=1, revision=?, data_json=?, updated_at=?, transaction_id=? WHERE id=?",
                            (new_rev, json.dumps(cur_data, ensure_ascii=False), now, tx["id"], el_id),
                        )
                        affected_ids.append(el_id)
                    else:
                        skipped_ids.append(el_id)

                elif after_deleted:
                    # Transaction deleted this element -> restore before unless modified later
                    if el_id in later_element_ids:
                        conflicts.append({"elementId": el_id, "field": "__element__", "reason": "modified_by_later_transaction"})
                        skipped_ids.append(el_id)
                        continue
                    restored = dict(before)
                    base_row = cur_row
                    if base_row is not None:
                        cur_data = json.loads(base_row["data_json"])
                        new_rev = self._next_revision(base_row, cur_data)
                    else:
                        new_rev = int(restored.get("revision", 0) or 0) + 1
                    restored["revision"] = new_rev
                    restored["updatedAt"] = now
                    restored["transactionId"] = tx["id"]
                    conn.execute(
                        "UPDATE elements SET data_json=?, z_index=?, revision=?, transaction_id=?, deleted=0, updated_at=? WHERE id=?",
                        (
                            json.dumps(restored, ensure_ascii=False),
                            int(restored.get("zIndex", 1)),
                            new_rev,
                            tx["id"],
                            now,
                            el_id,
                        ),
                    )
                    affected_ids.append(el_id)

                else:
                    # Transaction updated this element -> conflict-aware selective field revert
                    if not cur_row or int(cur_row["deleted"]) == 1:
                        conflicts.append({"elementId": el_id, "field": "__element__", "reason": "element_deleted_or_missing"})
                        skipped_ids.append(el_id)
                        continue

                    current = json.loads(cur_row["data_json"])
                    after_dict = after if isinstance(after, dict) else {}
                    changed_fields = entry.get("changedFields")
                    if changed_fields is None:
                        changed_fields = self._compute_changed_fields(before, after_dict)

                    reverted_any = False
                    for k in changed_fields:
                        if k == "__deleted__":
                            continue
                        if (
                            k in ("style", "meta")
                            and isinstance(before.get(k), dict)
                            and isinstance(after_dict.get(k), dict)
                            and isinstance(current.get(k), dict)
                        ):
                            merged = dict(current[k])
                            subkeys = set(before[k].keys()) | set(after_dict[k].keys())
                            for sk in subkeys:
                                if before[k].get(sk) == after_dict[k].get(sk):
                                    continue
                                if merged.get(sk) == after_dict[k].get(sk):
                                    if sk in before[k]:
                                        merged[sk] = before[k][sk]
                                    else:
                                        merged.pop(sk, None)
                                    reverted_any = True
                                else:
                                    conflicts.append(
                                        {
                                            "elementId": el_id,
                                            "field": f"{k}.{sk}",
                                            "reason": "modified_by_later_transaction",
                                        }
                                    )
                            current[k] = merged
                        else:
                            if current.get(k) == after_dict.get(k):
                                if k in before:
                                    current[k] = before[k]
                                else:
                                    current.pop(k, None)
                                reverted_any = True
                            else:
                                conflicts.append(
                                    {
                                        "elementId": el_id,
                                        "field": k,
                                        "reason": "modified_by_later_transaction",
                                    }
                                )

                    if reverted_any:
                        new_rev = self._next_revision(cur_row, current)
                        current["revision"] = new_rev
                        current["updatedAt"] = now
                        current["transactionId"] = tx["id"]
                        conn.execute(
                            "UPDATE elements SET data_json=?, z_index=?, revision=?, transaction_id=?, deleted=0, updated_at=? WHERE id=?",
                            (
                                json.dumps(current, ensure_ascii=False),
                                int(current.get("zIndex", 1)),
                                new_rev,
                                tx["id"],
                                now,
                                el_id,
                            ),
                        )
                        affected_ids.append(el_id)
                    else:
                        skipped_ids.append(el_id)

            conn.execute("UPDATE transactions SET undone=1 WHERE id=?", (tx["id"],))
            self._append_event_tx(
                conn,
                session_id,
                tx["page_id"],
                tx["author"],
                "transaction_undone",
                tx["id"],
                None,
                {"label": tx["label"], "affectedIds": affected_ids, "conflicts": conflicts, "skippedIds": skipped_ids},
            )
            conn.commit()
            return {
                "transactionId": tx["id"],
                "pageId": tx["page_id"],
                "author": tx["author"],
                "label": tx["label"],
                "affectedIds": affected_ids,
                "conflicts": conflicts,
                "skippedIds": skipped_ids,
            }

    def redo_last(self, session_id: str, author: AuthorType | None = None, page_id: str | None = None) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            sql = "SELECT * FROM transactions WHERE session_id = ? AND undone = 1"
            args: list[Any] = [session_id]
            if author:
                sql += " AND author = ?"
                args.append(author)
            if page_id:
                sql += " AND page_id = ?"
                args.append(page_id)
            sql += " ORDER BY rowid ASC LIMIT 1"
            tx = conn.execute(sql, args).fetchone()
            if not tx:
                return None

            snapshot = json.loads(tx["snapshot_json"])
            affected_ids: list[str] = []
            for entry in snapshot:
                el_id = entry["id"]
                before = entry.get("before")
                after = entry.get("after")
                before_deleted = bool(entry.get("beforeDeleted"))
                after_deleted = bool(entry.get("afterDeleted"))
                cur_row = conn.execute("SELECT * FROM elements WHERE id = ?", (el_id,)).fetchone()
                affected_ids.append(el_id)

                if after_deleted or after is None:
                    if cur_row:
                        cur_data = json.loads(cur_row["data_json"])
                        new_rev = self._next_revision(cur_row, cur_data)
                        cur_data["revision"] = new_rev
                        cur_data["updatedAt"] = now
                        cur_data["transactionId"] = tx["id"]
                        conn.execute(
                            "UPDATE elements SET deleted=1, revision=?, data_json=?, transaction_id=?, updated_at=? WHERE id=?",
                            (new_rev, json.dumps(cur_data, ensure_ascii=False), tx["id"], now, el_id),
                        )
                    else:
                        conn.execute("UPDATE elements SET deleted=1, updated_at=? WHERE id=?", (now, el_id))
                elif not before_deleted and cur_row and int(cur_row["deleted"]) == 0 and isinstance(before, dict):
                    current = json.loads(cur_row["data_json"])
                    changed_fields = entry.get("changedFields")
                    if changed_fields is None:
                        changed_fields = self._compute_changed_fields(before, after)
                    for k in changed_fields:
                        if k == "__deleted__":
                            continue
                        if (
                            k in ("style", "meta")
                            and isinstance(before.get(k), dict)
                            and isinstance(after.get(k), dict)
                            and isinstance(current.get(k), dict)
                        ):
                            merged = dict(current[k])
                            for sk in set(before[k].keys()) | set(after[k].keys()):
                                if before[k].get(sk) == after[k].get(sk):
                                    continue
                                if sk in after[k]:
                                    merged[sk] = after[k][sk]
                                else:
                                    merged.pop(sk, None)
                            current[k] = merged
                        elif k in after:
                            current[k] = after[k]
                        else:
                            current.pop(k, None)
                    new_rev = self._next_revision(cur_row, current)
                    current["revision"] = new_rev
                    current["updatedAt"] = now
                    current["transactionId"] = tx["id"]
                    conn.execute(
                        "UPDATE elements SET data_json=?, z_index=?, revision=?, transaction_id=?, deleted=0, updated_at=? WHERE id=?",
                        (
                            json.dumps(current, ensure_ascii=False),
                            int(current.get("zIndex", 1)),
                            new_rev,
                            tx["id"],
                            now,
                            el_id,
                        ),
                    )
                else:
                    restored = dict(after)
                    if cur_row is not None:
                        cur_data = json.loads(cur_row["data_json"])
                        new_rev = self._next_revision(cur_row, cur_data)
                    else:
                        new_rev = int(restored.get("revision", 0) or 0) + 1
                    restored["revision"] = new_rev
                    restored["updatedAt"] = now
                    restored["transactionId"] = tx["id"]
                    conn.execute(
                        "UPDATE elements SET data_json=?, z_index=?, revision=?, transaction_id=?, deleted=0, updated_at=? WHERE id=?",
                        (
                            json.dumps(restored, ensure_ascii=False),
                            int(restored.get("zIndex", 1)),
                            new_rev,
                            tx["id"],
                            now,
                            el_id,
                        ),
                    )
            conn.execute("UPDATE transactions SET undone=0 WHERE id=?", (tx["id"],))
            self._append_event_tx(
                conn,
                session_id,
                tx["page_id"],
                tx["author"],
                "transaction_redone",
                tx["id"],
                None,
                {"label": tx["label"], "affectedIds": affected_ids},
            )
            conn.commit()
            return {"transactionId": tx["id"], "pageId": tx["page_id"], "author": tx["author"], "label": tx["label"], "affectedIds": affected_ids}

    # ------------------------------------------------------------------
    # Events & Questions
    # ------------------------------------------------------------------
    def get_student_board_revision(self, session_id: str, page_id: str) -> int:
        """Return a cheap revision cursor for edits made outside the running tutor."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """SELECT id FROM events WHERE session_id = ? AND page_id = ? AND author <> 'agent'
                   AND event_type IN (
                       'element_added', 'element_updated', 'element_deleted', 'transaction_undone', 'transaction_redone'
                   )
                   ORDER BY id DESC LIMIT 1""",
                (session_id, page_id),
            ).fetchone()
        return int(row["id"]) if row else 0

    def get_events(self, session_id: str, limit: int = 200, since_id: int = 0) -> list[BoardEvent]:
        with self._lock, self._connect() as conn:
            if since_id > 0:
                rows = conn.execute(
                    "SELECT * FROM events WHERE session_id = ? AND id > ? ORDER BY id ASC LIMIT ?",
                    (session_id, since_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM events WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                    (session_id, limit),
                ).fetchall()
                rows = list(reversed(rows))
            return [
                BoardEvent(
                    id=r["id"],
                    sessionId=r["session_id"],
                    pageId=r["page_id"],
                    author=r["author"],
                    eventType=r["event_type"],
                    transactionId=r["transaction_id"],
                    elementId=r["element_id"],
                    payload=json.loads(r["payload_json"]),
                    createdAt=r["created_at"],
                )
                for r in rows
            ]

    def _row_to_question(self, row: sqlite3.Row) -> QuestionRecord:
        bbox = json.loads(row["bbox_json"]) if row["bbox_json"] else None
        return QuestionRecord(
            id=row["id"],
            sessionId=row["session_id"],
            pageId=row["page_id"],
            prompt=row["prompt"],
            actionType=row["action_type"],
            status=row["status"],
            elementIds=json.loads(row["element_ids_json"]),
            bbox=BBox(**bbox) if bbox else None,
            screenshotPath=row["screenshot_path"],
            contextText=row["context_text"],
            mathSources=json.loads(row["math_sources_json"]),
            agentResponse=row["agent_response"],
            createdAt=row["created_at"],
            updatedAt=row["updated_at"],
        )

    def create_question(self, session_id: str, page_id: str, q: QuestionCreate) -> QuestionRecord:
        now = utc_now_iso()
        qid = new_id("q")
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO questions (
                    id, session_id, page_id, prompt, action_type, status,
                    element_ids_json, bbox_json, screenshot_path, context_text, math_sources_json,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    qid,
                    session_id,
                    page_id,
                    q.prompt,
                    q.actionType,
                    json.dumps(q.elementIds),
                    json.dumps(q.bbox.model_dump()) if q.bbox else None,
                    q.screenshotPath,
                    q.contextText,
                    json.dumps(q.mathSources, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            self._append_event_tx(conn, session_id, page_id, "student", "question_created", None, qid, {"prompt": q.prompt, "actionType": q.actionType})
            conn.commit()
            return self._row_to_question(conn.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone())

    def list_questions(self, session_id: str, status: str | None = None) -> list[QuestionRecord]:
        with self._lock, self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM questions WHERE session_id = ? AND status = ? ORDER BY created_at DESC",
                    (session_id, status),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM questions WHERE session_id = ? ORDER BY created_at DESC",
                    (session_id,),
                ).fetchall()
            return [self._row_to_question(r) for r in rows]

    def update_question(
        self, question_id: str, status: str, response: str | None = None, *, session_id: str | None = None
    ) -> QuestionRecord:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone()
            if not row or (session_id is not None and row["session_id"] != session_id):
                raise KeyError(f"Question not found: {question_id}")
            conn.execute(
                "UPDATE questions SET status=?, agent_response=?, updated_at=? WHERE id=?",
                (status, response if response is not None else row["agent_response"], now, question_id),
            )
            self._append_event_tx(conn, row["session_id"], row["page_id"], "agent", "question_updated", None, question_id, {"status": status})
            conn.commit()
            return self._row_to_question(conn.execute("SELECT * FROM questions WHERE id=?", (question_id,)).fetchone())

    # ------------------------------------------------------------------
    # Documents
    # ------------------------------------------------------------------
    def save_document_meta(
        self,
        doc_id: str,
        session_id: str,
        filename: str,
        stored_path: str,
        mime_type: str,
        page_count: int,
        extracted_text: list[str],
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents (id, session_id, filename, stored_path, mime_type, page_count, extracted_text_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (doc_id, session_id, filename, stored_path, mime_type, page_count, json.dumps(extracted_text, ensure_ascii=False), now),
            )
            conn.commit()
        return {
            "id": doc_id,
            "sessionId": session_id,
            "filename": filename,
            "storedPath": stored_path,
            "mimeType": mime_type,
            "pageCount": page_count,
            "createdAt": now,
        }

    def list_documents(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM documents WHERE session_id = ? ORDER BY created_at DESC", (session_id,)).fetchall()
            return [
                {
                    "id": r["id"],
                    "sessionId": r["session_id"],
                    "filename": r["filename"],
                    "mimeType": r["mime_type"],
                    "pageCount": r["page_count"],
                    "createdAt": r["created_at"],
                }
                for r in rows
            ]

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            r = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
            if not r:
                return None
            return {
                "id": r["id"],
                "sessionId": r["session_id"],
                "filename": r["filename"],
                "storedPath": r["stored_path"],
                "mimeType": r["mime_type"],
                "pageCount": r["page_count"],
                "extractedText": json.loads(r["extracted_text_json"]),
                "createdAt": r["created_at"],
            }

    # ------------------------------------------------------------------
    # Classroom Agent Runtime & Persistent Chat History
    # ------------------------------------------------------------------
    def upsert_classroom_agent(
        self,
        session_id: str,
        *,
        conversation_id: str | None = None,
        workspace_path: str | None = None,
        pid: int | None = None,
        status: str | None = None,
        status_message: str | None = None,
        context_summary: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute("SELECT * FROM classroom_agents WHERE session_id = ?", (session_id,)).fetchone()
            if cur is None:
                conn.execute(
                    """
                    INSERT INTO classroom_agents
                        (session_id, conversation_id, workspace_path, pid, status, status_message, context_summary, last_activity, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        conversation_id,
                        workspace_path or str(WORKSPACE_ROOT),
                        pid,
                        status or "IDLE",
                        status_message or "",
                        context_summary or "",
                        now,
                        now,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE classroom_agents
                    SET conversation_id=?, workspace_path=?, pid=?, status=?, status_message=?, context_summary=?, last_activity=?, updated_at=?
                    WHERE session_id=?
                    """,
                    (
                        conversation_id if conversation_id is not None else cur["conversation_id"],
                        workspace_path if workspace_path is not None else cur["workspace_path"],
                        pid if pid is not None else cur["pid"],
                        status if status is not None else cur["status"],
                        status_message if status_message is not None else cur["status_message"],
                        context_summary if context_summary is not None else cur["context_summary"],
                        now,
                        now,
                        session_id,
                    ),
                )
            conn.commit()
            row = conn.execute("SELECT * FROM classroom_agents WHERE session_id = ?", (session_id,)).fetchone()
            return dict(row)

    def get_classroom_agent(self, session_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM classroom_agents WHERE session_id = ?", (session_id,)).fetchone()
            return dict(row) if row else None

    def clear_classroom_agent(self, session_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM classroom_agents WHERE session_id = ?", (session_id,))

    def add_chat_message(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        request_id: str | None = None,
        status: str = "completed",
        context: dict[str, Any] | None = None,
        attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        mid = new_id("msg")
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO chat_messages (id, session_id, request_id, role, content, status, context_json, attachments_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mid,
                    session_id,
                    request_id,
                    role,
                    content,
                    status,
                    json.dumps(context or {}, ensure_ascii=False),
                    json.dumps(attachments or [], ensure_ascii=False),
                    now,
                    now,
                ),
            )
            conn.commit()
            r = conn.execute("SELECT * FROM chat_messages WHERE id = ?", (mid,)).fetchone()
            return self._row_to_chat(r)

    def update_chat_message(
        self,
        msg_id: str,
        *,
        content: str | None = None,
        status: str | None = None,
        duration_seconds: float | None = None,
        error: str | None = None,
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute("SELECT * FROM chat_messages WHERE id = ?", (msg_id,)).fetchone()
            if not cur:
                return None
            conn.execute(
                """
                UPDATE chat_messages SET content=?, status=?, duration_seconds=?, error=?, updated_at=?
                WHERE id=?
                """,
                (
                    content if content is not None else cur["content"],
                    status if status is not None else cur["status"],
                    duration_seconds if duration_seconds is not None else cur["duration_seconds"],
                    error if error is not None else cur["error"],
                    now,
                    msg_id,
                ),
            )
            conn.commit()
            r = conn.execute("SELECT * FROM chat_messages WHERE id = ?", (msg_id,)).fetchone()
            return self._row_to_chat(r)

    def clear_chat_messages(self, session_id: str) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM chat_messages WHERE session_id = ?", (session_id,))
            conn.commit()
            return cur.rowcount or 0

    # ------------------------------------------------------------------
    # Pending Prompts (Human-in-the-loop single resume persistence)
    # ------------------------------------------------------------------
    def _row_to_pending_prompt(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "sessionId": row["session_id"],
            "pageId": row["page_id"],
            "requestId": row["request_id"],
            "runId": row["run_id"],
            "question": row["question"],
            "hint": row["hint"],
            "focusElementIds": json.loads(row["focus_element_ids_json"] or "[]"),
            "status": row["status"],
            "studentResponse": row["student_response"],
            "context": json.loads(row["context_json"] or "{}"),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def create_pending_prompt(
        self,
        session_id: str,
        page_id: str,
        request_id: str,
        run_id: str,
        question: str,
        hint: str = "",
        focus_element_ids: list[str] | None = None,
        context: dict[str, Any] | None = None,
        prompt_id: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        pid = prompt_id or new_id("pp")
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO pending_prompts (
                    id, session_id, page_id, request_id, run_id, question, hint,
                    focus_element_ids_json, status, student_response, context_json,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'waiting', NULL, ?, ?, ?)
                """,
                (
                    pid,
                    session_id,
                    page_id,
                    request_id,
                    run_id,
                    question,
                    hint,
                    json.dumps(focus_element_ids or [], ensure_ascii=False),
                    json.dumps(context or {}, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM pending_prompts WHERE id = ?", (pid,)).fetchone()
            return self._row_to_pending_prompt(row)

    def get_pending_prompt(self, prompt_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM pending_prompts WHERE id = ?", (prompt_id,)).fetchone()
            return self._row_to_pending_prompt(row) if row else None

    def get_active_pending_prompt(self, session_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM pending_prompts
                WHERE session_id = ? AND status = 'waiting'
                ORDER BY created_at DESC, rowid DESC LIMIT 1
                """,
                (session_id,),
            ).fetchone()
            return self._row_to_pending_prompt(row) if row else None

    def list_pending_prompts(self, session_id: str, status: str | None = None) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if status is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM pending_prompts
                    WHERE session_id = ? AND status = ?
                    ORDER BY created_at DESC, rowid DESC
                    """,
                    (session_id, status),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM pending_prompts
                    WHERE session_id = ?
                    ORDER BY created_at DESC, rowid DESC
                    """,
                    (session_id,),
                ).fetchall()
            return [self._row_to_pending_prompt(r) for r in rows]

    def resolve_pending_prompt(
        self,
        prompt_id: str,
        status: str,
        student_response: str | None = None,
        *,
        session_id: str | None = None,
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            if session_id is not None:
                cur = conn.execute(
                    """
                    UPDATE pending_prompts
                    SET status = ?, student_response = ?, updated_at = ?
                    WHERE id = ? AND session_id = ? AND status = 'waiting'
                    """,
                    (status, student_response, now, prompt_id, session_id),
                )
            else:
                cur = conn.execute(
                    """
                    UPDATE pending_prompts
                    SET status = ?, student_response = ?, updated_at = ?
                    WHERE id = ? AND status = 'waiting'
                    """,
                    (status, student_response, now, prompt_id),
                )
            if cur.rowcount == 0:
                return None
            conn.commit()
            row = conn.execute("SELECT * FROM pending_prompts WHERE id = ?", (prompt_id,)).fetchone()
            return self._row_to_pending_prompt(row) if row else None

    def delete_session(self, session_id: str) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT id FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if not row:
                return False
            lec_rows = conn.execute("SELECT id FROM lectures WHERE session_id = ?", (session_id,)).fetchall()
            for lr in lec_rows:
                conn.execute("DELETE FROM lecture_steps WHERE lecture_id = ?", (lr["id"],))
            conn.execute("DELETE FROM lectures WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM elements WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM pages WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM questions WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM pending_prompts WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM events WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM chat_messages WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM exercises WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM classroom_agents WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            conn.commit()
            return True

    def _row_to_chat(self, r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "sessionId": r["session_id"],
            "requestId": r["request_id"],
            "role": r["role"],
            "content": r["content"],
            "status": r["status"],
            "context": json.loads(r["context_json"]),
            "attachments": json.loads(r["attachments_json"]),
            "durationSeconds": r["duration_seconds"],
            "error": r["error"],
            "createdAt": r["created_at"],
            "updatedAt": r["updated_at"],
        }

    def list_chat_messages(self, session_id: str, limit: int = 120) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM chat_messages WHERE session_id = ? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
            return [self._row_to_chat(r) for r in reversed(rows)]

    def get_chat_history_before(self, session_id: str, user_message_id: str, limit: int = 6) -> list[tuple[str, str]]:
        """Return completed pairs before this queued user message, regardless of reply order."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT u.content AS question, a.content AS answer
                FROM chat_messages AS u
                JOIN chat_messages AS a ON a.rowid = (
                    SELECT rowid FROM chat_messages
                    WHERE session_id = u.session_id AND request_id = u.request_id
                      AND role = 'assistant' AND status = 'completed'
                    ORDER BY rowid DESC LIMIT 1
                )
                WHERE u.session_id = ? AND u.role = 'user' AND u.status <> 'cancelled'
                  AND u.rowid < (SELECT rowid FROM chat_messages WHERE session_id = ? AND id = ?)
                ORDER BY u.rowid DESC LIMIT ?
                """,
                (session_id, session_id, user_message_id, limit),
            ).fetchall()
        return [(row["question"], row["answer"]) for row in reversed(rows)]

