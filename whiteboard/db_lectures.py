"""Lecture script persistence mixin for WhiteboardDB."""

from __future__ import annotations

import json
import sqlite3

from .models import (
    ExplanationBlock,
    LectureInfo,
    LectureSelection,
    LectureStep,
    LectureStepCreate,
    LectureStepPatch,
    new_id,
    utc_now_iso,
)


class LectureRepoMixin:
    # ------------------------------------------------------------------
    # Synchronized Lectures & Teaching Steps
    # ------------------------------------------------------------------
    def _row_to_lecture(self, r: sqlite3.Row) -> LectureInfo:
        sel = json.loads(r["last_selection_json"]) if r["last_selection_json"] else None
        return LectureInfo(
            id=r["id"],
            sessionId=r["session_id"],
            pageId=r["page_id"],
            title=r["title"],
            subject=r["subject"],
            summary=r["summary"],
            currentStepId=r["current_step_id"],
            readingMode=r["reading_mode"],
            scrollY=float(r["scroll_y"] or 0.0),
            lastSelection=LectureSelection(**sel) if sel else None,
            createdAt=r["created_at"],
            updatedAt=r["updated_at"],
        )

    def _row_to_step(self, r: sqlite3.Row) -> LectureStep:
        return LectureStep(**json.loads(r["data_json"]))

    def list_lectures(self, session_id: str | None = None, page_id: str | None = None) -> list[LectureInfo]:
        with self._lock, self._connect() as conn:
            if session_id and page_id:
                rows = conn.execute(
                    "SELECT * FROM lectures WHERE session_id = ? AND page_id = ? ORDER BY updated_at DESC",
                    (session_id, page_id),
                ).fetchall()
            elif session_id:
                rows = conn.execute(
                    "SELECT * FROM lectures WHERE session_id = ? ORDER BY updated_at DESC",
                    (session_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM lectures ORDER BY updated_at DESC").fetchall()
            return [self._row_to_lecture(r) for r in rows]

    def get_lecture(self, lecture_id: str) -> LectureInfo:
        with self._lock, self._connect() as conn:
            r = conn.execute("SELECT * FROM lectures WHERE id = ?", (lecture_id,)).fetchone()
            if not r:
                raise KeyError(f"Lecture not found: {lecture_id}")
            return self._row_to_lecture(r)

    def get_active_lecture(self, session_id: str, page_id: str | None = None) -> LectureInfo | None:
        lectures = self.list_lectures(session_id=session_id, page_id=page_id) if page_id else []
        if lectures:
            return lectures[0]
        all_in_session = self.list_lectures(session_id=session_id)
        return all_in_session[0] if all_in_session else None

    def create_lecture(
        self,
        session_id: str,
        page_id: str,
        title: str,
        subject: str = "Toán học",
        summary: str = "",
    ) -> LectureInfo:
        now = utc_now_iso()
        lid = new_id("lec")
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO lectures (id, session_id, page_id, title, subject, summary, reading_mode, scroll_y, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'all', 0.0, ?, ?)
                """,
                (lid, session_id, page_id, title, subject, summary, now, now),
            )
            self._append_event_tx(conn, session_id, page_id, "agent", "lecture_created", None, lid, {"title": title})
            conn.commit()
        return self.get_lecture(lid)

    def update_lecture_state(
        self,
        lecture_id: str,
        *,
        title: str | None = None,
        summary: str | None = None,
        current_step_id: str | None = None,
        reading_mode: str | None = None,
        scroll_y: float | None = None,
        last_selection: LectureSelection | None = None,
    ) -> LectureInfo:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            r = conn.execute("SELECT * FROM lectures WHERE id = ?", (lecture_id,)).fetchone()
            if not r:
                raise KeyError(f"Lecture not found: {lecture_id}")
            new_mode = reading_mode if reading_mode in ("step", "all") else r["reading_mode"]
            new_sel = json.dumps(last_selection.model_dump(), ensure_ascii=False) if last_selection is not None else r["last_selection_json"]
            conn.execute(
                """
                UPDATE lectures
                SET title=?, summary=?, current_step_id=?, reading_mode=?, scroll_y=?, last_selection_json=?, updated_at=?
                WHERE id=?
                """,
                (
                    title if title is not None else r["title"],
                    summary if summary is not None else r["summary"],
                    current_step_id if current_step_id is not None else r["current_step_id"],
                    new_mode,
                    scroll_y if scroll_y is not None else r["scroll_y"],
                    new_sel,
                    now,
                    lecture_id,
                ),
            )
            conn.commit()
        return self.get_lecture(lecture_id)

    def list_lecture_steps(self, lecture_id: str) -> list[LectureStep]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM lecture_steps WHERE lecture_id = ? ORDER BY index_order ASC, created_at ASC",
                (lecture_id,),
            ).fetchall()
            return [self._row_to_step(r) for r in rows]

    def get_lecture_step(self, lecture_id: str, step_id_or_pk: str) -> LectureStep:
        with self._lock, self._connect() as conn:
            r = conn.execute(
                "SELECT * FROM lecture_steps WHERE lecture_id = ? AND (step_id = ? OR id = ?) LIMIT 1",
                (lecture_id, step_id_or_pk, step_id_or_pk),
            ).fetchone()
            if not r:
                raise KeyError(f"Step not found: {step_id_or_pk}")
            return self._row_to_step(r)

    def add_lecture_step(self, lecture_id: str, data: LectureStepCreate) -> LectureStep:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            lec = conn.execute("SELECT * FROM lectures WHERE id = ?", (lecture_id,)).fetchone()
            if not lec:
                raise KeyError(f"Lecture not found: {lecture_id}")
            cnt = int(conn.execute("SELECT COUNT(*) FROM lecture_steps WHERE lecture_id = ?", (lecture_id,)).fetchone()[0])
            step_code = data.stepId or f"step-{cnt + 1:02d}"
            step = LectureStep(
                id=new_id("lstep"),
                lectureId=lecture_id,
                stepId=step_code,
                indexOrder=cnt,
                title=data.title,
                narration=data.narration,
                formulas=data.formulas,
                elementIds=data.elementIds,
                highlightIds=data.highlightIds,
                focusBBox=data.focusBBox,
                simulationState=data.simulationState,
                simulationActions=data.simulationActions,
                thinkingQuestion=data.thinkingQuestion,
                explanations=data.explanations,
                createdAt=now,
                updatedAt=now,
            )
            conn.execute(
                """
                INSERT INTO lecture_steps (id, lecture_id, step_id, index_order, data_json, status, bookmarked, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'unread', 0, ?, ?)
                """,
                (step.id, lecture_id, step.stepId, step.indexOrder, json.dumps(step.model_dump(), ensure_ascii=False), now, now),
            )
            if not lec["current_step_id"]:
                conn.execute("UPDATE lectures SET current_step_id=?, updated_at=? WHERE id=?", (step.stepId, now, lecture_id))
            else:
                conn.execute("UPDATE lectures SET updated_at=? WHERE id=?", (now, lecture_id))
            self._append_event_tx(conn, lec["session_id"], lec["page_id"], "agent", "lecture_step_added", None, step.stepId, {"title": step.title})
            conn.commit()
            return step

    def update_lecture_step(self, lecture_id: str, step_id_or_pk: str, patch: LectureStepPatch) -> LectureStep:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            r = conn.execute(
                "SELECT * FROM lecture_steps WHERE lecture_id = ? AND (step_id = ? OR id = ?) LIMIT 1",
                (lecture_id, step_id_or_pk, step_id_or_pk),
            ).fetchone()
            if not r:
                raise KeyError(f"Step not found: {step_id_or_pk}")
            cur = json.loads(r["data_json"])
            for k, v in patch.model_dump(exclude_none=True).items():
                cur[k] = v
            cur["updatedAt"] = now
            step = LectureStep(**cur)
            conn.execute(
                "UPDATE lecture_steps SET data_json=?, status=?, bookmarked=?, updated_at=? WHERE id=?",
                (json.dumps(step.model_dump(), ensure_ascii=False), step.status, 1 if step.bookmarked else 0, now, r["id"]),
            )
            conn.execute("UPDATE lectures SET updated_at=? WHERE id=?", (now, lecture_id))
            conn.commit()
            return step

    def append_step_explanation(self, lecture_id: str, step_id_or_pk: str, block: ExplanationBlock) -> LectureStep:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            r = conn.execute(
                "SELECT * FROM lecture_steps WHERE lecture_id = ? AND (step_id = ? OR id = ?) LIMIT 1",
                (lecture_id, step_id_or_pk, step_id_or_pk),
            ).fetchone()
            if not r:
                raise KeyError(f"Step not found: {step_id_or_pk}")
            cur = json.loads(r["data_json"])
            exps = list(cur.get("explanations") or [])
            exps.append(block.model_dump())
            cur["explanations"] = exps
            cur["updatedAt"] = now
            step = LectureStep(**cur)
            conn.execute(
                "UPDATE lecture_steps SET data_json=?, updated_at=? WHERE id=?",
                (json.dumps(step.model_dump(), ensure_ascii=False), now, r["id"]),
            )
            conn.execute("UPDATE lectures SET updated_at=? WHERE id=?", (now, lecture_id))
            conn.commit()
            return step

    def delete_lecture(self, lecture_id: str) -> bool:
        with self._lock, self._connect() as conn:
            r = conn.execute("SELECT session_id, page_id FROM lectures WHERE id = ?", (lecture_id,)).fetchone()
            if not r:
                return False
            conn.execute("DELETE FROM lecture_steps WHERE lecture_id = ?", (lecture_id,))
            conn.execute("DELETE FROM lectures WHERE id = ?", (lecture_id,))
            self._append_event_tx(conn, r["session_id"], r["page_id"], "agent", "lecture_deleted", None, lecture_id, {})
            conn.commit()
            return True

    def clear_session_lectures(self, session_id: str) -> int:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT id FROM lectures WHERE session_id = ?", (session_id,)).fetchall()
            if not rows:
                return 0
            ids = [r["id"] for r in rows]
            placeholders = ",".join("?" for _ in ids)
            conn.execute(f"DELETE FROM lecture_steps WHERE lecture_id IN ({placeholders})", ids)
            conn.execute("DELETE FROM lectures WHERE session_id = ?", (session_id,))
            conn.commit()
            return len(ids)

