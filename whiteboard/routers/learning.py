"""Structured learning loop routes: Dashboard, Onboarding, Mastery, Exercises, SRS Reviews, Wrap-up, and PDF Search."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from ..context import AppContext
from ..learning_sync import sync_memory_markdown
from ..math_sandbox import run_math_sandbox
from ..math_verifier import Verdict, verify_answer_async

_VERDICT_TO_DB = {
    Verdict.CORRECT: "correct",
    Verdict.INCORRECT: "incorrect",
    Verdict.PARTIALLY_CORRECT: "partially_correct",
    Verdict.UNVERIFIABLE: "unverifiable",
    Verdict.INVALID_INPUT: "invalid_input",
    Verdict.VERIFICATION_ERROR: "verification_error",
}


def build_learning_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    db = ctx.db
    hub = ctx.hub

    @router.get("/api/learning/dashboard")
    async def learning_dashboard() -> dict[str, Any]:
        profile = db.get_learner_profile()
        mastery = db.list_topic_mastery()
        due_reviews = db.list_review_items(due_only=True)
        all_reviews = db.list_review_items(due_only=False)
        sessions = [s.model_dump() for s in db.list_sessions()[:8]]
        exercises = db.list_exercises()
        correct_count = sum(1 for e in exercises if e["verdict"] == "correct")
        return {
            "ok": True,
            "profile": profile,
            "mastery": mastery,
            "dueReviews": due_reviews,
            "allReviews": all_reviews,
            "recentSessions": sessions,
            "stats": {
                "totalTopics": len(mastery),
                "masteredTopics": sum(1 for m in mastery if m["level"] >= 4),
                "dueReviewCount": len(due_reviews),
                "totalExercises": len(exercises),
                "correctExercises": correct_count,
            },
        }

    @router.put("/api/learning/profile")
    async def save_profile(payload: dict[str, Any]) -> dict[str, Any]:
        goals = payload.get("goals")
        subjects = payload.get("subjects")
        style = payload.get("preferredStyle")
        profile = db.save_learner_profile(
            goals=[str(g).strip() for g in goals if str(g).strip()] if isinstance(goals, list) else None,
            preferred_style=str(style).strip() if isinstance(style, str) and style.strip() else None,
            subjects=[str(s).strip() for s in subjects if str(s).strip()] if isinstance(subjects, list) else None,
            mark_onboarded=bool(payload.get("markOnboarded", True)),
        )
        await asyncio.to_thread(sync_memory_markdown, db)
        return {"ok": True, "profile": profile}

    @router.get("/api/learning/mastery")
    async def list_mastery(subject: str | None = None) -> dict[str, Any]:
        return {"ok": True, "items": db.list_topic_mastery(subject)}

    @router.post("/api/learning/mastery")
    async def upsert_mastery(payload: dict[str, Any]) -> dict[str, Any]:
        item = db.upsert_topic_mastery(
            subject=str(payload.get("subject") or "Toán học"),
            topic=str(payload.get("topic") or "Tổng quát"),
            level=int(payload.get("level") or 0),
            evidence=str(payload.get("evidence") or ""),
            last_session_id=payload.get("lastSessionId"),
        )
        await asyncio.to_thread(sync_memory_markdown, db)
        return {"ok": True, "item": item}

    @router.get("/api/learning/exercises")
    async def list_exercises(session_id: str | None = None) -> dict[str, Any]:
        return {"ok": True, "exercises": db.list_exercises(session_id)}

    @router.post("/api/learning/exercises")
    async def create_exercise(payload: dict[str, Any]) -> dict[str, Any]:
        session_id = str(payload.get("sessionId") or db.ensure_default_session().id)
        prompt_md = str(payload.get("promptMd") or "").strip()
        if not prompt_md:
            raise HTTPException(400, "Nội dung bài tập đang trống.")
        ex = db.create_exercise(
            session_id=session_id,
            prompt_md=prompt_md,
            subject=str(payload.get("subject") or "Toán học"),
            topic=str(payload.get("topic") or ""),
            topic_id=payload.get("topicId"),
            bloom_level=str(payload.get("bloomLevel") or "apply"),
            hints=list(payload.get("hints") or []),
            expected_solution=str(payload.get("expectedSolution") or ""),
            verify_code=str(payload.get("verifyCode") or ""),
        )
        await hub.broadcast({"type": "exercise_created", "sessionId": session_id, "exercise": ex})
        return {"ok": True, "exercise": ex}

    @router.post("/api/learning/exercises/{exercise_id}/submit")
    async def submit_exercise(exercise_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        ex = db.get_exercise(exercise_id)
        if not ex:
            raise HTTPException(404, "Không tìm thấy bài tập.")
        student_answer = str(payload.get("answer") or "").strip()
        student_method = str(payload.get("method") or "").strip()[:600]
        if not student_answer:
            raise HTTPException(400, "Vui lòng nhập đáp án trước khi nộp.")

        verdict = "submitted"
        feedback = "Đã ghi nhận bài làm. Bạn có thể hỏi AI để xem giải thích chi tiết."
        verified_by_python = False
        verification_payload: dict[str, Any] | None = None

        if ex["verifyCode"].strip():
            code = f"student_answer = {student_answer!r}\n{ex['verifyCode']}"
            res = await run_math_sandbox(code)
            if res.get("ok"):
                raw_res = str(res.get("result") or res.get("stdout") or "").strip().lower()
                if raw_res in ("true", "1", "ok", "correct"):
                    verdict = "correct"
                    verified_by_python = True
                    feedback = "Đáp án đúng."
                elif raw_res in ("false", "0", "wrong", "incorrect"):
                    verdict = "incorrect"
                    verified_by_python = True
                    feedback = "Đáp án chưa khớp. Bạn có thể mở gợi ý để kiểm tra lại."
                else:
                    verdict = "submitted"
                    feedback = f"Kết quả kiểm chứng Python: {res.get('stdout') or res.get('result')}"
                verification_payload = {
                    "verdict": verdict.upper(),
                    "isCorrect": verdict == "correct",
                    "explanation": feedback,
                    "answerType": "sandbox_code",
                    "normalizedStudent": student_answer,
                    "normalizedExpected": ex["expectedSolution"],
                    "details": {"sandboxOutput": res.get("stdout") or res.get("result")},
                }
            else:
                verdict = "verification_error"
                verified_by_python = False
                err_msg = str(res.get("error") or res.get("stderr") or "Lỗi hoặc quá thời gian thực thi.")
                feedback = (
                    f"Không thể hoàn tất kiểm chứng tự động (lỗi hoặc quá thời gian): {err_msg}. "
                    "Đáp án của bạn chưa bị đánh dấu sai."
                )
                verification_payload = {
                    "verdict": Verdict.VERIFICATION_ERROR.value,
                    "isCorrect": False,
                    "explanation": feedback,
                    "answerType": "sandbox_code",
                    "normalizedStudent": student_answer,
                    "normalizedExpected": ex["expectedSolution"],
                    "details": {"error": err_msg},
                }
        elif ex["expectedSolution"].strip():
            v_res = await verify_answer_async(ex["expectedSolution"], student_answer)
            verdict = _VERDICT_TO_DB[v_res.verdict]
            feedback = v_res.explanation
            verified_by_python = v_res.verdict in (
                Verdict.CORRECT,
                Verdict.INCORRECT,
                Verdict.PARTIALLY_CORRECT,
            )
            verification_payload = v_res.to_dict()

        updated = db.update_exercise_submission(
            exercise_id,
            student_answer=student_answer,
            student_method=student_method,
            verdict=verdict,
            feedback=feedback,
            verified_by_python=verified_by_python,
        )
        topic_label = (ex.get("topic") or "Bài tập").strip()
        subject_label = (ex.get("subject") or "Toán học").strip()
        if verdict == "incorrect":
            db.record_misconception(
                subject=subject_label,
                topic=topic_label,
                concept=topic_label,
                observed_mistake=f"Trả lời '{student_answer[:120]}' chưa khớp cho bài: {ex['promptMd'][:140]}",
                evidence=feedback[:300],
                session_id=ex["sessionId"],
            )
        elif verdict == "correct":
            for item in db.list_misconceptions(subject=subject_label, limit=20):
                if item["status"] != "resolved" and item["topic"].lower() == topic_label.lower():
                    db.resolve_misconception(item["id"], evidence=f"Tự giải đúng bài tập {exercise_id}.")
        await hub.broadcast({"type": "exercise_updated", "sessionId": ex["sessionId"], "exercise": updated})
        response: dict[str, Any] = {"ok": True, "exercise": updated}
        if verification_payload is not None:
            response["verification"] = verification_payload
        return response

    @router.get("/api/learning/reviews")
    async def list_reviews(due_only: bool = False) -> dict[str, Any]:
        return {"ok": True, "items": db.list_review_items(due_only=due_only)}

    @router.post("/api/learning/reviews/{review_id}/complete")
    async def complete_review(review_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        quality = str(payload.get("quality") or "good").strip().lower()
        if quality not in ("again", "hard", "good"):
            raise HTTPException(400, "quality phải là 'again', 'hard' hoặc 'good'.")
        try:
            item = db.complete_review_item(review_id, quality)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await asyncio.to_thread(sync_memory_markdown, db)
        return {"ok": True, "item": item}

    @router.post("/api/learning/sessions/{session_id}/wrapup")
    async def wrapup_session(session_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        try:
            sess = db.get_session(session_id)
        except KeyError as exc:
            raise HTTPException(404, "Không tìm thấy bài học.") from exc

        topic = str(data.get("topic") or sess.title).strip()
        subject = str(data.get("subject") or sess.subject or "Toán học").strip()
        mistake_notes = str(data.get("mistakeNotes") or "").strip()

        exercises = db.list_exercises(sess.id)
        correct_ex = [e for e in exercises if e["verdict"] == "correct"]
        incorrect_ex = [e for e in exercises if e["verdict"] == "incorrect"]
        lectures = db.list_lectures(sess.id)
        step_titles: list[str] = []
        for lec in lectures:
            for st in db.list_lecture_steps(lec.id):
                step_titles.append(st.title)

        existing = next(
            (m for m in db.list_topic_mastery(subject) if m["topic"].lower() == topic.lower()),
            None,
        )
        cur_level = existing["level"] if existing else 0
        # Mastery rule: only increment above 2 when there is verified evidence of solved exercises
        if len(correct_ex) >= 2 and not incorrect_ex:
            next_level = min(5, max(cur_level + 1, 3))
            evidence = f"Tự giải đúng {len(correct_ex)}/{len(exercises)} bài tập kiểm chứng."
        elif len(correct_ex) >= 1:
            next_level = min(4, max(cur_level, 2))
            evidence = f"Giải đúng {len(correct_ex)}/{len(exercises)} bài tập trong buổi học."
        else:
            next_level = max(cur_level, 1)
            evidence = "Đã hoàn thành phần bài giảng (chưa có bằng chứng tự giải bài tập)."

        mastery = db.upsert_topic_mastery(
            subject=subject,
            topic=topic,
            level=next_level,
            evidence=evidence,
            last_session_id=sess.id,
        )

        due_date = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
        auto_mistakes = mistake_notes or (
            f"Còn {len(incorrect_ex)} bài tập chưa đúng cần xem lại." if incorrect_ex else ""
        )
        review = db.upsert_review_item(
            subject=subject,
            topic=topic,
            due_date=due_date,
            interval_days=1,
            last_result="studied",
            mistake_notes=auto_mistakes,
            topic_id=mastery["id"],
        )
        await asyncio.to_thread(sync_memory_markdown, db)
        return {
            "ok": True,
            "summary": {
                "sessionId": sess.id,
                "subject": subject,
                "topic": topic,
                "stepCount": len(step_titles),
                "keySteps": step_titles[:6],
                "exercisesTotal": len(exercises),
                "exercisesCorrect": len(correct_ex),
                "mastery": mastery,
                "nextReview": review,
            },
        }

    @router.get("/api/documents/search")
    async def search_documents(
        session_id: str | None = None,
        q: str = Query(default=""),
    ) -> dict[str, Any]:
        sess = db.get_session(session_id)
        return {"ok": True, "sessionId": sess.id, "query": q, "results": db.search_documents(sess.id, q)}

    return router
