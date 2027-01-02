"""Shared mastery, attempt, assistance, misconception, and review scheduling service."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

from ..db import WhiteboardDB
from ..models import new_id, utc_now_iso
from .evidence import (
    AssistanceStatus,
    ErrorCategory,
    EvidenceType,
    MisconceptionStatus,
    analyze_student_method,
    classify_assistance,
    infer_skill_id,
    normalize_key,
    topics_match,
)

# Product heuristic rubric (not a universal scientific measurement):
# 0: Unassessed, 1: Introduced, 2: Supported performance,
# 3: Independent performance on familiar problems,
# 4: Meaningful transfer to new variants,
# 5: Retained independent transfer after a meaningful delay.
REVIEW_LADDER_DAYS = (1, 3, 7, 14, 30)


def compute_next_review_interval(
    *,
    current_interval: int,
    quality: str,
    assistance_status: str = AssistanceStatus.INDEPENDENT.value,
    active_misconceptions: int = 0,
) -> int:
    """Compute bounded spaced-review interval without resetting unnecessarily."""
    cur = max(1, int(current_interval))
    if quality == "again":
        return 1
    if quality == "hard" or assistance_status != AssistanceStatus.INDEPENDENT.value:
        return max(1, min(cur, 3) if assistance_status == AssistanceStatus.SOLUTION_ASSISTED.value else cur)
    next_iv = next((d for d in REVIEW_LADDER_DAYS if d > cur), min(cur * 2, 60))
    if active_misconceptions > 0:
        next_iv = min(next_iv, max(3, cur))
    return max(1, min(next_iv, 60))


class MasteryService:
    """Single authoritative path for attempts, assistance, mastery, misconceptions, and SRS."""

    def __init__(self, db: WhiteboardDB) -> None:
        self.db = db

    def record_assistance_event(
        self,
        *,
        exercise_id: str,
        session_id: str,
        event_type: str,
        hint_level: int = 0,
        detail: str = "",
    ) -> dict[str, Any]:
        allowed = {"predefined_hint", "ai_hint", "partial_solution", "full_solution", "board_correction"}
        ev_type = event_type if event_type in allowed else "predefined_hint"
        eid = new_id("ast")
        now = utc_now_iso()
        with self.db._lock, self.db._connect() as conn:
            conn.execute(
                """
                INSERT INTO exercise_assistance_events
                    (id, exercise_id, session_id, event_type, hint_level, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (eid, exercise_id, session_id, ev_type, max(0, int(hint_level)), detail[:400], now),
            )
            conn.commit()
        return {
            "id": eid,
            "exerciseId": exercise_id,
            "sessionId": session_id,
            "eventType": ev_type,
            "hintLevel": max(0, int(hint_level)),
            "detail": detail[:400],
            "createdAt": now,
        }

    def list_assistance_events(self, exercise_id: str) -> list[dict[str, Any]]:
        with self.db._lock, self.db._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM exercise_assistance_events WHERE exercise_id = ? ORDER BY created_at ASC",
                (exercise_id,),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "exerciseId": r["exercise_id"],
                    "sessionId": r["session_id"],
                    "eventType": r["event_type"],
                    "hintLevel": int(r["hint_level"]),
                    "detail": r["detail"],
                    "createdAt": r["created_at"],
                }
                for r in rows
            ]

    def list_attempts(self, exercise_id: str) -> list[dict[str, Any]]:
        with self.db._lock, self.db._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM exercise_attempts WHERE exercise_id = ? ORDER BY attempt_number ASC",
                (exercise_id,),
            ).fetchall()
            return [self._row_to_attempt(r) for r in rows]

    @staticmethod
    def _row_to_attempt(r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "exerciseId": r["exercise_id"],
            "sessionId": r["session_id"],
            "skillIds": json.loads(r["skill_ids_json"] or "[]"),
            "attemptNumber": int(r["attempt_number"]),
            "clientSubmissionId": r["client_submission_id"],
            "studentAnswer": r["student_answer"],
            "studentMethod": r["student_method"],
            "verdict": r["verdict"],
            "verificationStatus": r["verification_status"],
            "methodAssessment": r["method_assessment"],
            "errorCategory": r["error_category"],
            "feedback": r["feedback"],
            "hintCount": int(r["hint_count"]),
            "highestHintLevel": int(r["highest_hint_level"]),
            "solutionRevealed": bool(r["solution_revealed"]),
            "relevantAiAssistance": bool(r["relevant_ai_assistance"]),
            "assistanceStatus": r["assistance_status"],
            "exerciseVariant": r["exercise_variant"],
            "assessmentContext": r["assessment_context"],
            "submittedAt": r["submitted_at"],
        }

    def record_exercise_attempt(
        self,
        *,
        exercise: dict[str, Any],
        student_answer: str,
        student_method: str,
        verdict: str,
        feedback: str,
        verified_by_python: bool,
        verification_details: dict[str, Any] | None = None,
        client_submission_id: str | None = None,
        hint_count: int | None = None,
        highest_hint_level: int | None = None,
        solution_revealed: bool | None = None,
        relevant_ai_assistance: bool | None = None,
        skill_ids: list[str] | None = None,
        exercise_variant: str = "standard",
        assessment_context: str = "practice",
    ) -> dict[str, Any]:
        """Persist a new attempt without overwriting history, update skill mastery and misconceptions."""
        exercise_id = exercise["id"]
        session_id = exercise["sessionId"]
        subject = (exercise.get("subject") or "Toán học").strip()
        topic = (exercise.get("topic") or "Bài tập").strip()
        primary_skill_id, primary_skill_name = infer_skill_id(
            topic,
            exercise.get("promptMd") or "",
            explicit_skill=(skill_ids[0] if skill_ids else ""),
        )
        all_skills = list(dict.fromkeys([primary_skill_id, *(normalize_key(s) for s in (skill_ids or []) if s)]))

        # 1. Deduplicate identical network retries via client_submission_id
        clean_sub_id = (client_submission_id or "").strip() or None
        if clean_sub_id:
            with self.db._lock, self.db._connect() as conn:
                existing = conn.execute(
                    "SELECT * FROM exercise_attempts WHERE exercise_id = ? AND client_submission_id = ?",
                    (exercise_id, clean_sub_id),
                ).fetchone()
                if existing:
                    return {
                        "deduplicated": True,
                        "attempt": self._row_to_attempt(existing),
                        "exercise": self.db.get_exercise(exercise_id),
                    }

        # 2. Aggregate persisted assistance events + payload overrides
        events = self.list_assistance_events(exercise_id)
        db_hints = sum(1 for e in events if e["eventType"] in ("predefined_hint", "ai_hint"))
        db_max_hint = max((e["hintLevel"] for e in events), default=0)
        db_sol = any(e["eventType"] in ("full_solution", "partial_solution") for e in events)
        db_ai = any(e["eventType"] in ("ai_hint", "board_correction") for e in events)

        eff_hint_count = max(db_hints, int(hint_count or 0))
        eff_max_hint = max(db_max_hint, int(highest_hint_level or 0))
        eff_sol = bool(db_sol or solution_revealed)
        eff_ai = bool(db_ai or relevant_ai_assistance)
        assistance = classify_assistance(
            hint_count=eff_hint_count,
            highest_hint_level=eff_max_hint,
            solution_revealed=eff_sol,
            relevant_ai_assistance=eff_ai,
        )

        # 3. Reasoning-aware method analysis
        method_eval = analyze_student_method(
            verdict=verdict,
            student_answer=student_answer,
            student_method=student_method,
            expected_solution=exercise.get("expectedSolution") or "",
            verification_details=verification_details,
        )
        effective_verdict = method_eval.overrides_verdict or verdict
        effective_feedback = feedback
        if method_eval.feedback_note and method_eval.feedback_note not in effective_feedback:
            effective_feedback = f"{effective_feedback} {method_eval.feedback_note}".strip()

        verification_status = "verified_python" if verified_by_python else "unverified"
        attempt_id = new_id("att")
        now = utc_now_iso()

        with self.db._lock, self.db._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(attempt_number), 0) AS n FROM exercise_attempts WHERE exercise_id = ?",
                (exercise_id,),
            ).fetchone()
            attempt_number = int(row["n"]) + 1
            conn.execute(
                """
                INSERT INTO exercise_attempts (
                    id, exercise_id, session_id, skill_ids_json, attempt_number,
                    client_submission_id, student_answer, student_method, verdict,
                    verification_status, method_assessment, error_category, feedback,
                    hint_count, highest_hint_level, solution_revealed, relevant_ai_assistance,
                    assistance_status, exercise_variant, assessment_context, submitted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    attempt_id,
                    exercise_id,
                    session_id,
                    json.dumps(all_skills, ensure_ascii=False),
                    attempt_number,
                    clean_sub_id,
                    student_answer,
                    student_method,
                    effective_verdict,
                    verification_status,
                    method_eval.status,
                    method_eval.error_category.value,
                    effective_feedback,
                    eff_hint_count,
                    eff_max_hint,
                    int(eff_sol),
                    int(eff_ai),
                    assistance.value,
                    exercise_variant[:40],
                    assessment_context[:40],
                    now,
                ),
            )
            # Update latest snapshot on exercises table for UI backward compatibility
            conn.execute(
                """
                UPDATE exercises
                SET student_answer = ?, student_method = ?, verdict = ?, feedback = ?,
                    verified_by_python = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    student_answer,
                    student_method,
                    effective_verdict,
                    effective_feedback,
                    int(verified_by_python),
                    now,
                    exercise_id,
                ),
            )
            conn.commit()
            att_row = conn.execute("SELECT * FROM exercise_attempts WHERE id = ?", (attempt_id,)).fetchone()
            attempt_dict = self._row_to_attempt(att_row)

        # 4. Update skill mastery & evidence log
        self._apply_attempt_to_skill_mastery(
            subject=subject,
            topic=topic,
            skill_id=primary_skill_id,
            skill_name=primary_skill_name,
            session_id=session_id,
            attempt=attempt_dict,
        )

        # 5. Update misconceptions strictly scoped to skill_id / concept
        self._update_misconceptions_for_attempt(
            subject=subject,
            topic=topic,
            skill_id=primary_skill_id,
            skill_name=primary_skill_name,
            exercise=exercise,
            attempt=attempt_dict,
            assistance=assistance,
            error_category=method_eval.error_category,
        )

        return {
            "deduplicated": False,
            "attempt": attempt_dict,
            "exercise": self.db.get_exercise(exercise_id),
        }

    def _log_evidence_once(
        self,
        conn: sqlite3.Connection,
        *,
        evidence_key: str,
        session_id: str | None,
        subject: str,
        topic: str,
        skill_id: str,
        evidence_type: EvidenceType,
        payload: dict[str, Any],
    ) -> bool:
        """Insert evidence row idempotently. Returns True if newly recorded, False if duplicate."""
        existing = conn.execute(
            "SELECT 1 FROM learning_evidence_log WHERE evidence_key = ?",
            (evidence_key,),
        ).fetchone()
        if existing:
            return False
        conn.execute(
            """
            INSERT INTO learning_evidence_log
                (id, evidence_key, session_id, subject, topic, skill_id, evidence_type, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id("evd"),
                evidence_key,
                session_id,
                subject,
                topic,
                skill_id,
                evidence_type.value,
                json.dumps(payload, ensure_ascii=False),
                utc_now_iso(),
            ),
        )
        return True

    def _apply_attempt_to_skill_mastery(
        self,
        *,
        subject: str,
        topic: str,
        skill_id: str,
        skill_name: str,
        session_id: str,
        attempt: dict[str, Any],
    ) -> dict[str, Any]:
        verdict = attempt["verdict"]
        assistance = attempt["assistanceStatus"]
        variant = attempt["exerciseVariant"]
        context = attempt["assessmentContext"]
        is_independent = assistance == AssistanceStatus.INDEPENDENT.value
        is_correct = verdict == "correct"

        if is_correct and is_independent:
            if context == "delayed_retrieval":
                ev_type = EvidenceType.DELAYED_INDEPENDENT
            elif variant in ("transfer", "new_representation", "applied"):
                ev_type = EvidenceType.TRANSFER
            else:
                ev_type = EvidenceType.INDEPENDENT_CORRECT
        elif is_correct:
            ev_type = EvidenceType.ASSISTED_PRACTICE
        else:
            ev_type = EvidenceType.INDEPENDENT_INCORRECT if is_independent else EvidenceType.ASSISTED_PRACTICE

        now = utc_now_iso()
        with self.db._lock, self.db._connect() as conn:
            inserted = self._log_evidence_once(
                conn,
                evidence_key=f"attempt:{attempt['id']}",
                session_id=session_id,
                subject=subject,
                topic=topic,
                skill_id=skill_id,
                evidence_type=ev_type,
                payload={
                    "exerciseId": attempt["exerciseId"],
                    "verdict": verdict,
                    "assistanceStatus": assistance,
                    "variant": variant,
                    "context": context,
                },
            )
            row = conn.execute(
                "SELECT * FROM skill_mastery WHERE subject = ? AND topic = ? AND skill_id = ?",
                (subject, topic, skill_id),
            ).fetchone()
            if not row:
                sid = new_id("skm")
                conn.execute(
                    """
                    INSERT INTO skill_mastery (
                        id, subject, topic, skill_id, skill_name, prerequisites_json,
                        level, exposure_count, assisted_count, independent_correct_count,
                        independent_attempt_count, transfer_count, retention_count,
                        last_evidence, last_assessed_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, '[]', 0, 0, 0, 0, 0, 0, 0, '', NULL, ?)
                    """,
                    (sid, subject, topic, skill_id, skill_name, now),
                )
                row = conn.execute("SELECT * FROM skill_mastery WHERE id = ?", (sid,)).fetchone()

            if not inserted:
                conn.commit()
                return self._row_to_skill_mastery(row)

            # Compute distinct independently solved exercises for this skill so
            # resubmitting the same exercise repeatedly cannot inflate mastery!
            distinct_indep_ex = int(
                conn.execute(
                    """
                    SELECT COUNT(DISTINCT exercise_id) AS c
                    FROM exercise_attempts
                    WHERE session_id = ? AND verdict = 'correct' AND assistance_status = 'independent'
                      AND skill_ids_json LIKE ?
                    """,
                    (session_id, f'%"{skill_id}"%'),
                ).fetchone()["c"]
            )
            distinct_transfer_ex = int(
                conn.execute(
                    """
                    SELECT COUNT(DISTINCT exercise_id) AS c
                    FROM exercise_attempts
                    WHERE verdict = 'correct' AND assistance_status = 'independent'
                      AND exercise_variant IN ('transfer', 'new_representation', 'applied')
                      AND skill_ids_json LIKE ?
                    """,
                    (f'%"{skill_id}"%',),
                ).fetchone()["c"]
            )
            distinct_retention_ex = int(
                conn.execute(
                    """
                    SELECT COUNT(DISTINCT exercise_id) AS c
                    FROM exercise_attempts
                    WHERE verdict = 'correct' AND assistance_status = 'independent'
                      AND assessment_context = 'delayed_retrieval'
                      AND skill_ids_json LIKE ?
                    """,
                    (f'%"{skill_id}"%',),
                ).fetchone()["c"]
            )
            total_distinct_indep_ex = int(
                conn.execute(
                    """
                    SELECT COUNT(DISTINCT exercise_id) AS c
                    FROM exercise_attempts
                    WHERE verdict = 'correct' AND assistance_status = 'independent'
                      AND skill_ids_json LIKE ?
                    """,
                    (f'%"{skill_id}"%',),
                ).fetchone()["c"]
            )

            assisted_cnt = int(row["assisted_count"]) + (0 if is_independent else 1)
            indep_att = int(row["independent_attempt_count"]) + (1 if is_independent else 0)
            indep_cor = max(int(row["independent_correct_count"]), total_distinct_indep_ex)
            transfer_cnt = max(int(row["transfer_count"]), distinct_transfer_ex)
            retention_cnt = max(int(row["retention_count"]), distinct_retention_ex)
            exposure_cnt = int(row["exposure_count"])

            # Compute heuristic level strictly from distinct exercise evidence:
            # - Assisted/solution-revealed practice caps at level 2.
            # - Single exercise retries cannot inflate level 1 -> 3 or 3 -> 5.
            cur_lvl = int(row["level"])
            if retention_cnt >= 1 and transfer_cnt >= 1 and total_distinct_indep_ex >= 2:
                next_lvl = 5
            elif transfer_cnt >= 1 and total_distinct_indep_ex >= 2:
                next_lvl = max(cur_lvl, 4)
            elif total_distinct_indep_ex >= 2 or (
                distinct_indep_ex >= 1 and verdict == "correct" and is_independent and attempt["attemptNumber"] == 1
            ):
                next_lvl = max(cur_lvl, 3)
            elif assisted_cnt >= 1 and is_correct:
                next_lvl = max(cur_lvl, 2)
            elif exposure_cnt >= 1 or indep_att >= 1 or assisted_cnt >= 1:
                next_lvl = max(cur_lvl, 1)
            else:
                next_lvl = cur_lvl

            # Never grant independent mastery (>= 3) from assisted attempt alone
            if not is_independent and next_lvl > cur_lvl and next_lvl >= 3:
                next_lvl = max(cur_lvl, 2)

            evidence_note = (
                f"{ev_type.value}: {verdict} ({assistance}), "
                f"độc lập {indep_cor}/{indep_att}, có hỗ trợ {assisted_cnt}."
            )
            conn.execute(
                """
                UPDATE skill_mastery
                SET level = ?, assisted_count = ?, independent_correct_count = ?,
                    independent_attempt_count = ?, transfer_count = ?, retention_count = ?,
                    last_evidence = ?, last_assessed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    next_lvl,
                    assisted_cnt,
                    indep_cor,
                    indep_att,
                    transfer_cnt,
                    retention_cnt,
                    evidence_note,
                    now,
                    now,
                    row["id"],
                ),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM skill_mastery WHERE id = ?", (row["id"],)).fetchone()
            return self._row_to_skill_mastery(updated)

    def _update_misconceptions_for_attempt(
        self,
        *,
        subject: str,
        topic: str,
        skill_id: str,
        skill_name: str,
        exercise: dict[str, Any],
        attempt: dict[str, Any],
        assistance: AssistanceStatus,
        error_category: ErrorCategory,
    ) -> None:
        verdict = attempt["verdict"]
        if verdict == "incorrect":
            # Do not infer a confirmed permanent misconception from a single slip.
            self.record_misconception(
                subject=subject,
                topic=topic,
                concept=skill_name,
                skill_id=skill_id,
                error_category=error_category.value,
                observed_mistake=f"Trả lời '{attempt['studentAnswer'][:120]}' chưa khớp cho bài: {exercise['promptMd'][:140]}",
                evidence=attempt["feedback"][:300],
                session_id=exercise["sessionId"],
            )
        elif verdict == "correct":
            # Only an INDEPENDENT correct attempt on a matching skill can improve/resolve a misconception!
            # Copying a revealed solution or solving an unrelated skill must NOT resolve it.
            if assistance != AssistanceStatus.INDEPENDENT:
                return
            is_new_problem_remediation = attempt["attemptNumber"] == 1 or attempt["exerciseVariant"] != "standard"
            with self.db._lock, self.db._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT * FROM learner_misconceptions
                    WHERE subject = ? AND status != 'resolved'
                    """,
                    (subject,),
                ).fetchall()
                now = utc_now_iso()
                for row in rows:
                    row_skill = (row["skill_id"] or "").strip() or infer_skill_id(row["topic"], row["concept"])[0]
                    inferred_row_skill = infer_skill_id(row["topic"], row["concept"])[0]
                    if row_skill != skill_id and inferred_row_skill != skill_id:
                        continue
                    next_status = (
                        MisconceptionStatus.RESOLVED.value
                        if is_new_problem_remediation
                        else MisconceptionStatus.IMPROVING.value
                    )
                    ev = f"Tự giải đúng độc lập bài {exercise['id']} (lần {attempt['attemptNumber']})."
                    conn.execute(
                        "UPDATE learner_misconceptions SET status = ?, evidence = ?, updated_at = ? WHERE id = ?",
                        (next_status, ev, now, row["id"]),
                    )
                conn.commit()

    def record_misconception(
        self,
        *,
        subject: str,
        topic: str,
        concept: str,
        observed_mistake: str,
        evidence: str = "",
        session_id: str | None = None,
        skill_id: str = "",
        error_category: str = ErrorCategory.UNKNOWN.value,
    ) -> dict[str, Any]:
        subj = subject.strip()[:60] or "Toán học"
        top = topic.strip()[:140] or "Tổng quát"
        con = concept.strip()[:140] or top
        sk = normalize_key(skill_id) if skill_id.strip() else infer_skill_id(top, con)[0]
        mistake = observed_mistake.strip()[:400]
        ev = evidence.strip()[:1000]
        now = utc_now_iso()
        with self.db._lock, self.db._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM learner_misconceptions WHERE subject = ? AND topic = ? AND concept = ?",
                (subj, top, con),
            ).fetchone()
            if existing:
                mid = existing["id"]
                next_count = int(existing["evidence_count"]) + 1
                next_confidence = min(0.95, 0.35 + 0.2 * next_count)
                if next_count >= 3:
                    next_status = MisconceptionStatus.CONFIRMED.value
                elif next_count == 2:
                    next_status = MisconceptionStatus.NEEDS_REVIEW.value
                else:
                    next_status = MisconceptionStatus.OBSERVED.value
                conn.execute(
                    """
                    UPDATE learner_misconceptions
                    SET skill_id = ?, error_category = ?, observed_mistake = ?, evidence = ?,
                        evidence_count = ?, confidence = ?, status = ?,
                        last_session_id = COALESCE(?, last_session_id),
                        last_observed_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        sk,
                        error_category,
                        mistake or existing["observed_mistake"],
                        ev or existing["evidence"],
                        next_count,
                        next_confidence,
                        next_status,
                        session_id,
                        now,
                        now,
                        mid,
                    ),
                )
            else:
                mid = new_id("mis")
                conn.execute(
                    """
                    INSERT INTO learner_misconceptions (
                        id, subject, topic, concept, skill_id, error_category,
                        observed_mistake, evidence, evidence_count, confidence,
                        status, last_session_id, last_observed_at, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 0.4, 'observed', ?, ?, ?, ?)
                    """,
                    (mid, subj, top, con, sk, error_category, mistake, ev, session_id, now, now, now),
                )
            conn.commit()
            row = conn.execute("SELECT * FROM learner_misconceptions WHERE id = ?", (mid,)).fetchone()
            return self._row_to_misconception(row)

    @staticmethod
    def _row_to_misconception(r: sqlite3.Row) -> dict[str, Any]:
        cols = set(r.keys())
        return {
            "id": r["id"],
            "subject": r["subject"],
            "topic": r["topic"],
            "concept": r["concept"],
            "skillId": r["skill_id"] if "skill_id" in cols else "",
            "errorCategory": r["error_category"] if "error_category" in cols else "unknown",
            "observedMistake": r["observed_mistake"],
            "evidence": r["evidence"],
            "evidenceCount": int(r["evidence_count"]),
            "confidence": float(r["confidence"]),
            "status": r["status"],
            "lastSessionId": r["last_session_id"],
            "lastObservedAt": r["last_observed_at"],
            "updatedAt": r["updated_at"],
        }

    @staticmethod
    def _row_to_skill_mastery(r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "subject": r["subject"],
            "topic": r["topic"],
            "skillId": r["skill_id"],
            "skillName": r["skill_name"],
            "prerequisites": json.loads(r["prerequisites_json"] or "[]"),
            "level": int(r["level"]),
            "exposureCount": int(r["exposure_count"]),
            "assistedCount": int(r["assisted_count"]),
            "independentCorrectCount": int(r["independent_correct_count"]),
            "independentAttemptCount": int(r["independent_attempt_count"]),
            "transferCount": int(r["transfer_count"]),
            "retentionCount": int(r["retention_count"]),
            "lastEvidence": r["last_evidence"],
            "lastAssessedAt": r["last_assessed_at"],
            "updatedAt": r["updated_at"],
        }

    def list_skill_mastery(self, subject: str | None = None, topic: str | None = None) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if subject:
            clauses.append("subject = ?")
            params.append(subject)
        if topic:
            clauses.append("topic = ?")
            params.append(topic)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.db._lock, self.db._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM skill_mastery {where} ORDER BY subject ASC, topic ASC, updated_at DESC",
                params,
            ).fetchall()
            return [self._row_to_skill_mastery(r) for r in rows]

    def record_exposure(self, *, subject: str, topic: str, session_id: str, skill_name: str = "") -> None:
        """Record passive lecture/simulation exposure without inflating mastery above level 1."""
        sk_id, sk_name = infer_skill_id(topic, explicit_skill=skill_name)
        now = utc_now_iso()
        with self.db._lock, self.db._connect() as conn:
            self._log_evidence_once(
                conn,
                evidence_key=f"exposure:{session_id}:{normalize_key(subject)}:{sk_id}",
                session_id=session_id,
                subject=subject,
                topic=topic,
                skill_id=sk_id,
                evidence_type=EvidenceType.EXPOSURE,
                payload={"sessionId": session_id},
            )
            row = conn.execute(
                "SELECT * FROM skill_mastery WHERE subject = ? AND topic = ? AND skill_id = ?",
                (subject, topic, sk_id),
            ).fetchone()
            if row:
                next_lvl = max(int(row["level"]), 1)
                conn.execute(
                    "UPDATE skill_mastery SET level = ?, exposure_count = exposure_count + 1, updated_at = ? WHERE id = ?",
                    (next_lvl, now, row["id"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO skill_mastery (
                        id, subject, topic, skill_id, skill_name, prerequisites_json,
                        level, exposure_count, last_evidence, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, '[]', 1, 1, 'Đã tiếp cận bài giảng (chưa có bằng chứng tự giải).', ?)
                    """,
                    (new_id("skm"), subject, topic, sk_id, sk_name, now),
                )
            conn.commit()

    def record_validated_mastery(
        self,
        *,
        subject: str,
        topic: str,
        level: int,
        evidence: str,
        last_session_id: str | None = None,
    ) -> dict[str, Any]:
        """Single validated entry point for manual/agent topic_mastery writes.

        Rejects level >= 3 unless backed by actual independent attempts in SQLite
        or explicit independent-assessment evidence (never passive/short/generic text).
        """
        lvl = max(0, min(5, int(level)))
        subj = subject.strip()[:60] or "Toán học"
        top = topic.strip()[:140] or "Tổng quát"
        ev = evidence.strip()[:2000]
        if lvl > 0 and not ev:
            raise ValueError("Cần ghi rõ bằng chứng từ bài làm hoặc câu trả lời của người học.")
        if lvl >= 3:
            low = ev.casefold()
            has_passive = any(
                phrase in low
                for phrase in (
                    "đã giảng", "da giang", "đã giải thích", "da giai thich",
                    "đã xem", "da xem", "đã nhớ", "da nho", "nói đã hiểu", "noi da hieu",
                    "hiểu bài", "hieu bai", "ai explained", "watched", "tổng kết", "tong ket",
                )
            )
            has_strong_proof = any(
                proof in low
                for proof in (
                    "độc lập", "doc lap", "tự làm", "tu lam", "tự giải", "tu giai",
                    "trả lời đúng", "tra loi dung", "solved independently", "verified", "independent",
                )
            )
            # Check if DB actually has independent correct attempts for this subject/topic
            with self.db._lock, self.db._connect() as conn:
                db_attempts = conn.execute(
                    """
                    SELECT COUNT(DISTINCT a.exercise_id) AS c
                    FROM exercise_attempts a
                    JOIN exercises e ON e.id = a.exercise_id
                    WHERE a.verdict = 'correct' AND a.assistance_status = 'independent'
                      AND e.subject = ?
                    """,
                    (subj,),
                ).fetchone()["c"]
            if has_passive or len(ev) < 16 or (not has_strong_proof and int(db_attempts) == 0):
                raise ValueError(
                    "Không thể ghi nhận mức thành thạo >= 3 chỉ từ nhận xét chung, tiếp cận thụ động hay tự báo cáo. "
                    "Cần bằng chứng người học tự giải đúng độc lập."
                )

        existing = next(
            (m for m in self.db.list_topic_mastery(subj) if topics_match(m["topic"], top)),
            None,
        )
        canonical_topic = existing["topic"] if existing else top
        item = self.db.upsert_topic_mastery(
            subject=subj,
            topic=canonical_topic,
            level=lvl,
            evidence=ev,
            last_session_id=last_session_id,
        )
        with self.db._lock, self.db._connect() as conn:
            self._log_evidence_once(
                conn,
                evidence_key=f"manual_mastery:{normalize_key(subj)}:{normalize_key(canonical_topic)}:{lvl}:{normalize_key(ev[:60])}",
                session_id=last_session_id,
                subject=subj,
                topic=canonical_topic,
                skill_id=normalize_key(canonical_topic),
                evidence_type=EvidenceType.INDEPENDENT_CORRECT if lvl >= 3 else EvidenceType.EXPOSURE,
                payload={"level": lvl, "evidence": ev[:200]},
            )
            conn.commit()
        return item

    def wrapup_session(
        self,
        *,
        session_id: str,
        topic: str,
        subject: str,
        mistake_notes: str = "",
    ) -> dict[str, Any]:
        """Idempotent session wrapup.

        - Filters exercises strictly to matching subject & topic (no cross-topic contamination).
        - Uses independent attempt evidence (solution-revealed or hinted attempts cap at level 2).
        - Repeated wrapups with no new evidence are idempotent and never inflate mastery.
        - Preserves established review intervals (> 1 day) instead of resetting them to 1.
        """
        sess = self.db.get_session(session_id)
        all_exercises = self.db.list_exercises(sess.id)
        # Filter strictly to exercises belonging to the wrapped-up subject & topic
        matching_exercises = [
            e
            for e in all_exercises
            if topics_match(e.get("topic") or "", topic)
            and (not e.get("subject") or normalize_key(e["subject"]) == normalize_key(subject))
        ]

        independent_correct_ids: list[str] = []
        assisted_correct_ids: list[str] = []
        incorrect_ids: list[str] = []

        for ex in matching_exercises:
            attempts = self.list_attempts(ex["id"])
            if attempts:
                latest = attempts[-1]
                if latest["verdict"] == "correct":
                    if latest["assistanceStatus"] == AssistanceStatus.INDEPENDENT.value:
                        independent_correct_ids.append(ex["id"])
                    else:
                        assisted_correct_ids.append(ex["id"])
                elif latest["verdict"] in ("incorrect", "partially_correct"):
                    incorrect_ids.append(ex["id"])
            else:
                # Backward compatibility for legacy exercises created before schema v3
                if ex["verdict"] == "correct":
                    independent_correct_ids.append(ex["id"])
                elif ex["verdict"] in ("incorrect", "partially_correct"):
                    incorrect_ids.append(ex["id"])

        lectures = self.db.list_lectures(sess.id)
        step_titles = [
            st.title for lec in lectures for st in self.db.list_lecture_steps(lec.id)
        ]

        existing = next(
            (m for m in self.db.list_topic_mastery(subject) if topics_match(m["topic"], topic)),
            None,
        )
        cur_level = existing["level"] if existing else 0

        # Deterministic evidence signature so repeated wrapups with the exact same evidence
        # are 100% idempotent and NEVER increment cur_level again.
        evidence_sig = (
            f"wrapup:{sess.id}:{normalize_key(subject)}:{normalize_key(topic)}:"
            f"indep={','.join(sorted(independent_correct_ids))}:"
            f"assist={','.join(sorted(assisted_correct_ids))}:"
            f"inc={','.join(sorted(incorrect_ids))}"
        )

        with self.db._lock, self.db._connect() as conn:
            is_new_evidence = self._log_evidence_once(
                conn,
                evidence_key=evidence_sig,
                session_id=sess.id,
                subject=subject,
                topic=topic,
                skill_id=normalize_key(topic),
                evidence_type=EvidenceType.WRAPUP,
                payload={
                    "independentCorrect": len(independent_correct_ids),
                    "assistedCorrect": len(assisted_correct_ids),
                    "incorrect": len(incorrect_ids),
                },
            )
            conn.commit()

        if not is_new_evidence and existing is not None:
            mastery = existing
        else:
            if len(independent_correct_ids) >= 2 and not incorrect_ids:
                # Cap at 3 from a single session's familiar problems; never blind +1 on repeat!
                next_level = max(cur_level, 3)
                evidence = (
                    f"Tự giải đúng độc lập {len(independent_correct_ids)}/{len(matching_exercises)} "
                    f"bài tập kiểm chứng cho chủ đề {topic}."
                )
            elif len(independent_correct_ids) >= 1 or len(assisted_correct_ids) >= 1:
                next_level = max(cur_level, 2)
                evidence = (
                    f"Hoàn thành {len(independent_correct_ids)} bài độc lập và "
                    f"{len(assisted_correct_ids)} bài có hỗ trợ cho chủ đề {topic}."
                )
            else:
                next_level = max(cur_level, 1)
                evidence = "Đã tiếp cận nội dung bài giảng (chưa có bằng chứng tự giải bài tập cùng chủ đề)."

            canonical_topic = existing["topic"] if existing else topic
            mastery = self.db.upsert_topic_mastery(
                subject=subject,
                topic=canonical_topic,
                level=next_level,
                evidence=evidence,
                last_session_id=sess.id,
            )

        # Preserve established spaced-review schedule instead of resetting interval_days to 1
        existing_review = next(
            (r for r in self.db.list_review_items(due_only=False) if r["subject"] == subject and topics_match(r["topic"], topic)),
            None,
        )
        review_topic = existing_review["topic"] if existing_review else (existing["topic"] if existing else topic)
        auto_mistakes = mistake_notes or (
            f"Còn {len(incorrect_ids)} bài tập chưa đúng cần xem lại." if incorrect_ids else ""
        )
        if existing_review and int(existing_review["intervalDays"]) > 1 and not incorrect_ids:
            review = self.db.upsert_review_item(
                subject=subject,
                topic=review_topic,
                due_date=existing_review["dueDate"],
                interval_days=existing_review["intervalDays"],
                last_result=existing_review["lastResult"],
                mistake_notes=auto_mistakes,
                topic_id=mastery["id"],
            )
        else:
            due_date = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
            review = self.db.upsert_review_item(
                subject=subject,
                topic=review_topic,
                due_date=due_date,
                interval_days=1,
                last_result="studied",
                mistake_notes=auto_mistakes,
                topic_id=mastery["id"],
            )

        return {
            "sessionId": sess.id,
            "subject": subject,
            "topic": topic,
            "stepCount": len(step_titles),
            "keySteps": step_titles[:6],
            "exercisesTotal": len(matching_exercises),
            "exercisesCorrect": len(independent_correct_ids) + len(assisted_correct_ids),
            "independentCorrect": len(independent_correct_ids),
            "assistedCorrect": len(assisted_correct_ids),
            "idempotentReplay": not is_new_evidence,
            "mastery": mastery,
            "nextReview": review,
        }

    def complete_review(
        self,
        review_id: str,
        quality: str,
        *,
        verified_recall: bool = False,
        assistance_status: str = AssistanceStatus.INDEPENDENT.value,
    ) -> dict[str, Any]:
        """Complete a spaced review item.

        Self-reported 'good' ('Đã nhớ') updates the review interval but NEVER
        silently promotes topic/skill mastery to verified level >= 3.
        """
        with self.db._lock, self.db._connect() as conn:
            row = conn.execute("SELECT * FROM review_items WHERE id = ?", (review_id,)).fetchone()
            if not row:
                raise KeyError(f"Review item not found: {review_id}")
            mis_rows = conn.execute(
                "SELECT topic FROM learner_misconceptions WHERE subject = ? AND status != 'resolved'",
                (row["subject"],),
            ).fetchall()
            active_mis = sum(1 for m in mis_rows if topics_match(m["topic"], row["topic"]))
            next_iv = compute_next_review_interval(
                current_interval=int(row["interval_days"]),
                quality=quality,
                assistance_status=assistance_status,
                active_misconceptions=int(active_mis),
            )
            due_date = (datetime.now(UTC) + timedelta(days=next_iv)).date().isoformat()
            now = utc_now_iso()
            ev_type = EvidenceType.VERIFIED_RECALL if verified_recall else EvidenceType.SELF_REPORTED_REVIEW
            conn.execute(
                """
                UPDATE review_items
                SET due_date = ?, interval_days = ?, last_result = ?, updated_at = ?
                WHERE id = ?
                """,
                (due_date, next_iv, quality if verified_recall else f"self_{quality}", now, review_id),
            )
            self._log_evidence_once(
                conn,
                evidence_key=f"review:{review_id}:{now}",
                session_id=None,
                subject=row["subject"],
                topic=row["topic"],
                skill_id=normalize_key(row["topic"]),
                evidence_type=ev_type,
                payload={"quality": quality, "verifiedRecall": verified_recall, "nextIntervalDays": next_iv},
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM review_items WHERE id = ?", (review_id,)).fetchone()
            return {
                "id": updated["id"],
                "topicId": updated["topic_id"],
                "subject": updated["subject"],
                "topic": updated["topic"],
                "dueDate": updated["due_date"],
                "intervalDays": int(updated["interval_days"]),
                "lastResult": updated["last_result"],
                "mistakeNotes": updated["mistake_notes"],
                "updatedAt": updated["updated_at"],
                "verifiedRecall": verified_recall,
            }
