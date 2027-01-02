"""Structured learning loop mixin (profile, mastery, exercises, SRS, PDF search) for WhiteboardDB."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .models import new_id, utc_now_iso


class LearningRepoMixin:
    # ------------------------------------------------------------------
    # Structured Learning Loop (Profile, Mastery, Exercises, SRS, PDF Search)
    # ------------------------------------------------------------------
    def get_learner_profile(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM learner_profile WHERE id = 1").fetchone()
            if not row:
                return {
                    "onboarded": False,
                    "goals": [],
                    "preferredStyle": "Trực giác trước, công thức sau",
                    "subjects": ["Toán học", "Vật lý", "Xác suất Thống kê"],
                    "onboardedAt": None,
                    "updatedAt": None,
                }
            return {
                "onboarded": bool(row["onboarded_at"]),
                "goals": json.loads(row["goals_json"]),
                "preferredStyle": row["preferred_style"],
                "subjects": json.loads(row["subjects_json"]),
                "onboardedAt": row["onboarded_at"],
                "updatedAt": row["updated_at"],
            }

    def save_learner_profile(
        self,
        *,
        goals: list[str] | None = None,
        preferred_style: str | None = None,
        subjects: list[str] | None = None,
        mark_onboarded: bool = True,
    ) -> dict[str, Any]:
        cur = self.get_learner_profile()
        now = utc_now_iso()
        next_goals = goals if goals is not None else cur["goals"]
        next_style = preferred_style if preferred_style is not None else cur["preferredStyle"]
        next_subjects = subjects if subjects is not None else cur["subjects"]
        onboarded_at = cur["onboardedAt"] or (now if mark_onboarded else None)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO learner_profile (id, goals_json, preferred_style, subjects_json, onboarded_at, updated_at)
                VALUES (1, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    goals_json = excluded.goals_json,
                    preferred_style = excluded.preferred_style,
                    subjects_json = excluded.subjects_json,
                    onboarded_at = COALESCE(learner_profile.onboarded_at, excluded.onboarded_at),
                    updated_at = excluded.updated_at
                """,
                (
                    json.dumps(next_goals, ensure_ascii=False),
                    next_style,
                    json.dumps(next_subjects, ensure_ascii=False),
                    onboarded_at,
                    now,
                ),
            )
            conn.commit()
        return self.get_learner_profile()

    def list_topic_mastery(self, subject: str | None = None, *, limit: int = -1) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if subject:
                rows = conn.execute(
                    "SELECT * FROM topic_mastery WHERE subject = ? ORDER BY updated_at DESC LIMIT ?",
                    (subject, limit),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM topic_mastery ORDER BY subject ASC, updated_at DESC LIMIT ?", (limit,)).fetchall()
            return [
                {
                    "id": r["id"],
                    "subject": r["subject"],
                    "topic": r["topic"],
                    "level": int(r["level"]),
                    "evidence": r["evidence"],
                    "lastSessionId": r["last_session_id"],
                    "updatedAt": r["updated_at"],
                }
                for r in rows
            ]

    def upsert_topic_mastery(
        self,
        *,
        subject: str,
        topic: str,
        level: int,
        evidence: str = "",
        last_session_id: str | None = None,
    ) -> dict[str, Any]:
        lvl = max(0, min(5, int(level)))
        subj = subject.strip()[:60] or "Toán học"
        top = topic.strip()[:140] or "Tổng quát"
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM topic_mastery WHERE subject = ? AND topic = ?",
                (subj, top),
            ).fetchone()
            if existing:
                tid = existing["id"]
                conn.execute(
                    """
                    UPDATE topic_mastery
                    SET level = ?, evidence = ?, last_session_id = COALESCE(?, last_session_id), updated_at = ?
                    WHERE id = ?
                    """,
                    (lvl, evidence or existing["evidence"], last_session_id, now, tid),
                )
            else:
                tid = new_id("mst")
                conn.execute(
                    """
                    INSERT INTO topic_mastery (id, subject, topic, level, evidence, last_session_id, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (tid, subj, top, lvl, evidence, last_session_id, now),
                )
            conn.commit()
            r = conn.execute("SELECT * FROM topic_mastery WHERE id = ?", (tid,)).fetchone()
            return {
                "id": r["id"],
                "subject": r["subject"],
                "topic": r["topic"],
                "level": int(r["level"]),
                "evidence": r["evidence"],
                "lastSessionId": r["last_session_id"],
                "updatedAt": r["updated_at"],
            }

    def _row_to_exercise(self, r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "sessionId": r["session_id"],
            "topicId": r["topic_id"],
            "subject": r["subject"],
            "topic": r["topic"],
            "bloomLevel": r["bloom_level"],
            "promptMd": r["prompt_md"],
            "hints": json.loads(r["hints_json"]),
            "expectedSolution": r["expected_solution"],
            "verifyCode": r["verify_code"],
            "studentAnswer": r["student_answer"],
            "studentMethod": r["student_method"],
            "verdict": r["verdict"],
            "feedback": r["feedback"],
            "verifiedByPython": bool(r["verified_by_python"]),
            "createdAt": r["created_at"],
            "updatedAt": r["updated_at"],
        }

    def list_exercises(self, session_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if session_id:
                rows = conn.execute(
                    "SELECT * FROM exercises WHERE session_id = ? ORDER BY created_at ASC",
                    (session_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM exercises ORDER BY created_at DESC LIMIT 100").fetchall()
            return [self._row_to_exercise(r) for r in rows]

    def get_exercise(self, exercise_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            r = conn.execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
            return self._row_to_exercise(r) if r else None

    def create_exercise(
        self,
        *,
        session_id: str,
        prompt_md: str,
        subject: str = "Toán học",
        topic: str = "",
        topic_id: str | None = None,
        bloom_level: str = "apply",
        hints: list[str] | None = None,
        expected_solution: str = "",
        verify_code: str = "",
    ) -> dict[str, Any]:
        eid = new_id("ex")
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO exercises (
                    id, session_id, topic_id, subject, topic, bloom_level,
                    prompt_md, hints_json, expected_solution, verify_code,
                    student_answer, verdict, feedback, verified_by_python, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 'pending', '', 0, ?, ?)
                """,
                (
                    eid,
                    session_id,
                    topic_id,
                    subject[:60],
                    topic[:140],
                    bloom_level[:30],
                    prompt_md,
                    json.dumps(hints or [], ensure_ascii=False),
                    expected_solution,
                    verify_code,
                    now,
                    now,
                ),
            )
            conn.commit()
            r = conn.execute("SELECT * FROM exercises WHERE id = ?", (eid,)).fetchone()
            return self._row_to_exercise(r)

    def update_exercise_submission(
        self,
        exercise_id: str,
        *,
        student_answer: str,
        verdict: str,
        feedback: str,
        verified_by_python: bool = False,
        student_method: str = "",
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute("SELECT id FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
            if not cur:
                raise KeyError(f"Exercise not found: {exercise_id}")
            conn.execute(
                """
                UPDATE exercises
                SET student_answer = ?, student_method = ?, verdict = ?, feedback = ?, verified_by_python = ?, updated_at = ?
                WHERE id = ?
                """,
                (student_answer, student_method, verdict, feedback, int(verified_by_python), now, exercise_id),
            )
            conn.commit()
            r = conn.execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
            return self._row_to_exercise(r)

    def _row_to_review(self, r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "topicId": r["topic_id"],
            "subject": r["subject"],
            "topic": r["topic"],
            "dueDate": r["due_date"],
            "intervalDays": int(r["interval_days"]),
            "lastResult": r["last_result"],
            "mistakeNotes": r["mistake_notes"],
            "updatedAt": r["updated_at"],
        }

    def list_review_items(self, due_only: bool = False, *, limit: int = -1) -> list[dict[str, Any]]:
        today = utc_now_iso()[:10]
        with self._lock, self._connect() as conn:
            if due_only:
                rows = conn.execute(
                    "SELECT * FROM review_items WHERE due_date <= ? ORDER BY due_date ASC LIMIT ?",
                    (today, limit),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM review_items ORDER BY due_date ASC LIMIT ?", (limit,)).fetchall()
            return [self._row_to_review(r) for r in rows]

    def upsert_review_item(
        self,
        *,
        subject: str,
        topic: str,
        due_date: str,
        interval_days: int = 1,
        last_result: str = "new",
        mistake_notes: str = "",
        topic_id: str | None = None,
    ) -> dict[str, Any]:
        subj = subject.strip()[:60] or "Toán học"
        top = topic.strip()[:140] or "Tổng quát"
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM review_items WHERE subject = ? AND topic = ?",
                (subj, top),
            ).fetchone()
            if existing:
                rid = existing["id"]
                merged_notes = mistake_notes if mistake_notes else existing["mistake_notes"]
                conn.execute(
                    """
                    UPDATE review_items
                    SET topic_id = COALESCE(?, topic_id), due_date = ?, interval_days = ?,
                        last_result = ?, mistake_notes = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (topic_id, due_date, max(1, int(interval_days)), last_result, merged_notes, now, rid),
                )
            else:
                rid = new_id("rev")
                conn.execute(
                    """
                    INSERT INTO review_items (
                        id, topic_id, subject, topic, due_date, interval_days, last_result, mistake_notes, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (rid, topic_id, subj, top, due_date, max(1, int(interval_days)), last_result, mistake_notes, now),
                )
            conn.commit()
            r = conn.execute("SELECT * FROM review_items WHERE id = ?", (rid,)).fetchone()
            return self._row_to_review(r)

    def complete_review_item(self, review_id: str, quality: str) -> dict[str, Any]:
        from datetime import UTC, datetime, timedelta

        ladder = [1, 3, 7, 14, 30]
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM review_items WHERE id = ?", (review_id,)).fetchone()
            if not row:
                raise KeyError(f"Review item not found: {review_id}")
            cur_iv = int(row["interval_days"])
            if quality == "again":
                next_iv = 1
            elif quality == "hard":
                next_iv = max(1, cur_iv)
            else:
                next_iv = next((d for d in ladder if d > cur_iv), min(cur_iv * 2, 60))
            due_date = (datetime.now(UTC) + timedelta(days=next_iv)).date().isoformat()
            now = utc_now_iso()
            conn.execute(
                """
                UPDATE review_items
                SET due_date = ?, interval_days = ?, last_result = ?, updated_at = ?
                WHERE id = ?
                """,
                (due_date, next_iv, quality, now, review_id),
            )
            conn.commit()
            r = conn.execute("SELECT * FROM review_items WHERE id = ?", (review_id,)).fetchone()
            return self._row_to_review(r)

    def search_documents(self, session_id: str, query: str, *, document_id: str | None = None) -> list[dict[str, Any]]:
        needle = query.strip().lower()
        pages = self.list_pages(session_id)
        page_by_doc_page = {
            (p.documentId, p.documentPage): p.id
            for p in pages
            if p.documentId and p.documentPage is not None
        }
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, filename, page_count, extracted_text_json FROM documents "
                "WHERE session_id = ? AND (? IS NULL OR id = ?) ORDER BY created_at DESC",
                (session_id, document_id, document_id),
            ).fetchall()
        results: list[dict[str, Any]] = []
        for r in rows:
            texts: list[str] = json.loads(r["extracted_text_json"] or "[]")
            doc_id = r["id"]
            if not needle:
                doc_pages = [
                    {
                        "pageNumber": idx + 1,
                        "pageId": page_by_doc_page.get((doc_id, idx + 1)),
                        "snippet": (txt or "").strip()[:120],
                    }
                    for idx, txt in enumerate(texts)
                ]
                results.append(
                    {
                        "documentId": doc_id,
                        "filename": r["filename"],
                        "pageCount": int(r["page_count"]),
                        "matches": doc_pages,
                    }
                )
                continue
            matches = []
            for idx, txt in enumerate(texts):
                low = (txt or "").lower()
                pos = low.find(needle)
                if pos != -1:
                    start = max(0, pos - 40)
                    end = min(len(txt), pos + len(needle) + 80)
                    snippet = txt[start:end].replace("\n", " ").strip()
                    matches.append(
                        {
                            "pageNumber": idx + 1,
                            "pageId": page_by_doc_page.get((doc_id, idx + 1)),
                            "snippet": snippet,
                        }
                    )
            if matches:
                results.append(
                    {
                        "documentId": doc_id,
                        "filename": r["filename"],
                        "pageCount": int(r["page_count"]),
                        "matches": matches,
                    }
                )
        return results
