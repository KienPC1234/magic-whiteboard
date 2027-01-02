"""Classroom experience tests for Live Teaching Director, Timeline, Interruption, and Restart."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from whiteboard.db import WhiteboardDB
from whiteboard.models import ElementCreate, LectureStepCreate
from whiteboard.server import create_app
from whiteboard.teaching import (
    InterruptionKind,
    TeachingDirector,
    classify_interruption,
    compute_segment_duration_ms,
)


def _setup_lesson_with_steps(db: WhiteboardDB) -> tuple[str, str, list[str]]:
    sess = db.create_session("Đạo hàm từ đầu", subject="Toán học")
    page_id = sess.activePageId
    assert page_id is not None

    el1 = db.add_element(sess.id, page_id, ElementCreate(type="text", content="Đồ thị quãng đường s(t)"))
    el2 = db.add_element(sess.id, page_id, ElementCreate(type="formula", mathSource=r"\frac{f(x+h)-f(x)}{h}"))
    el3 = db.add_element(sess.id, page_id, ElementCreate(type="formula", mathSource=r"f'(x) = \lim_{h \to 0}\frac{f(x+h)-f(x)}{h}"))

    lec = db.create_lecture(
        session_id=sess.id,
        page_id=page_id,
        title="Đạo hàm từ đầu",
        subject="Toán học",
        summary="Từ vận tốc trung bình đến độ dốc tiếp tuyến",
    )
    db.add_lecture_step(
        lec.id,
        LectureStepCreate(
            title="Bước 1: Bài toán chuyển động",
            narration="Ta bắt đầu bằng một đồ thị quãng đường theo thời gian để hình dung tốc độ thay đổi.",
            elementIds=[el1.id],
        ),
    )
    db.add_lecture_step(
        lec.id,
        LectureStepCreate(
            title="Bước 2: Cát tuyến và vận tốc trung bình",
            narration="Nối hai điểm trên đường cong ta được cát tuyến biểu diễn vận tốc trung bình.",
            elementIds=[el2.id],
            thinkingQuestion="Khi hai điểm tiến lại gần nhau hơn, đường cát tuyến thay đổi thế nào?",
        ),
    )
    db.add_lecture_step(
        lec.id,
        LectureStepCreate(
            title="Bước 3: Giới hạn và định nghĩa đạo hàm",
            narration="Cho h tiến về 0, cát tuyến trở thành tiếp tuyến và ta thu được định nghĩa đạo hàm.",
            elementIds=[el3.id],
        ),
    )
    return sess.id, page_id, [el1.id, el2.id, el3.id]


def test_progressive_timeline_sync_and_passive_playback_no_false_mastery(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "live.db")
    sid, pid, el_ids = _setup_lesson_with_steps(db)
    events: list[dict] = []

    async def capture(ev: dict) -> None:
        events.append(ev)

    director = TeachingDirector(db, capture)
    tl = asyncio.run(director.sync_from_lecture(sid, pid, auto_play=True))
    assert tl is not None
    assert tl.status == "playing"
    assert len(tl.segments) == 3

    # Progressive visibility: at segment 0, only el1 is revealed; el2 and el3 remain future elements
    assert tl.revealed_element_ids() == [el_ids[0]]
    assert tl.future_element_ids() == [el_ids[1], el_ids[2]]

    # Advance through all segments passively without mandatory clicks
    tl2 = asyncio.run(director.next_segment(sid, pid))
    assert tl2 is not None and tl2.current_segment_index == 1
    assert tl2.revealed_element_ids() == [el_ids[0], el_ids[1]]
    assert tl2.future_element_ids() == [el_ids[2]]
    assert tl2.current_segment is not None
    assert tl2.current_segment.question_kind is not None
    assert tl2.current_segment.question_kind.value == "optional_reflection"

    tl3 = asyncio.run(director.next_segment(sid, pid))
    assert tl3 is not None and tl3.current_segment_index == 2
    assert tl3.future_element_ids() == []

    tl4 = asyncio.run(director.next_segment(sid, pid))
    assert tl4 is not None and tl4.status == "completed"

    # Passive viewing must NOT grant independent mastery (>= 3)
    assert all(m["level"] <= 1 for m in db.list_topic_mastery("Toán học"))


def test_natural_interruption_explicit_pause_and_resume(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "interrupt.db")
    sid, pid, _ = _setup_lesson_with_steps(db)
    director = TeachingDirector(db)
    asyncio.run(director.sync_from_lecture(sid, pid, auto_play=True))
    asyncio.run(director.next_segment(sid, pid))  # Move to segment 1

    # Explicit pause stays paused and is handled directly without an LLM call
    pause_res = asyncio.run(director.handle_student_message(sid, pid, "Dừng lại để mình đọc."))
    assert pause_res["interruptionKind"] == InterruptionKind.EXPLICIT_PAUSE.value
    assert pause_res["handledDirectly"] is True
    assert director.get_timeline(sid, pid).status == "paused"

    # Resume restores exact segment 1
    resume_res = asyncio.run(director.handle_student_message(sid, pid, "Tiếp tục đi."))
    assert resume_res["interruptionKind"] == InterruptionKind.RESUME.value
    assert resume_res["handledDirectly"] is True
    resumed_tl = director.get_timeline(sid, pid)
    assert resumed_tl.status == "playing"
    assert resumed_tl.current_segment_index == 1

    # Natural clarification pauses and returns visible segment context for AI
    clar_res = asyncio.run(director.handle_student_message(sid, pid, "Khoan, tại sao h lại tiến về 0?"))
    assert clar_res["interruptionKind"] == InterruptionKind.TEMPORARY_CLARIFICATION.value
    assert clar_res["handledDirectly"] is False
    assert clar_res["presentationContext"]["segmentIndex"] == 1
    assert director.get_timeline(sid, pid).status == "interrupted"

    # Repeat simpler sets adaptiveReexplain=True
    simpler = asyncio.run(director.handle_student_message(sid, pid, "Giải thích đoạn vừa rồi theo cách dễ hơn."))
    assert simpler["interruptionKind"] == InterruptionKind.REPEAT_SIMPLER.value
    assert simpler["presentationContext"]["adaptiveReexplain"] is True


def test_restart_restores_exact_position_and_filters_deleted_elements(tmp_path: Path):
    db_path = tmp_path / "restart.db"
    db = WhiteboardDB(db_path)
    sid, pid, el_ids = _setup_lesson_with_steps(db)
    director = TeachingDirector(db)
    asyncio.run(director.sync_from_lecture(sid, pid, auto_play=True))
    asyncio.run(director.next_segment(sid, pid))
    asyncio.run(director.pause(sid, pid, reason="explicit_student_pause"))

    # Delete element 2 on board; timeline validation must drop stale reference
    db.delete_element(el_ids[1], author="student")

    # Simulate application restart with a fresh WhiteboardDB & TeachingDirector
    db_restarted = WhiteboardDB(db_path)
    director_restarted = TeachingDirector(db_restarted)
    restored = director_restarted.get_timeline(sid, pid)
    assert restored is not None
    assert restored.status == "paused"
    assert restored.current_segment_index == 1
    assert el_ids[1] not in restored.segments[1].element_ids
    assert all(a.target != el_ids[1] for a in restored.segments[1].actions)


def test_adaptive_pacing_scales_with_complexity_and_speed():
    short_ms = compute_segment_duration_ms(narration="Đạo hàm là độ dốc.", playback_speed=1.0)
    complex_ms = compute_segment_duration_ms(
        narration="Ta xét giới hạn $f'(x) = \\lim_{h \\to 0} \\frac{f(x+h)-f(x)}{h}$ khi điểm B tiến dần về điểm A trên đồ thị.",
        has_formula=True,
        has_simulation=True,
        has_reflection=True,
        playback_speed=1.0,
    )
    fast_ms = compute_segment_duration_ms(
        narration="Ta xét giới hạn $f'(x) = \\lim_{h \\to 0} \\frac{f(x+h)-f(x)}{h}$ khi điểm B tiến dần về điểm A trên đồ thị.",
        has_formula=True,
        has_simulation=True,
        has_reflection=True,
        playback_speed=1.5,
    )
    assert complex_ms > short_ms
    assert fast_ms < complex_ms


def test_teaching_rest_endpoints_and_direct_chat_interruption():
    app = create_app()
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    db = WhiteboardDB()
    sid, pid, _ = _setup_lesson_with_steps(db)

    sync = client.post("/api/teaching/sync", json={"sessionId": sid, "pageId": pid, "autoPlay": True})
    assert sync.status_code == 200
    assert sync.json()["timeline"]["status"] == "playing"

    # Direct speed adjustment via natural Vietnamese chat message
    chat_speed = client.post("/api/classroom/chat", json={"sessionId": sid, "pageId": pid, "prompt": "Nói chậm lại."})
    assert chat_speed.status_code == 200
    assert chat_speed.json()["handledDirectly"] is True
    assert chat_speed.json()["timeline"]["playbackSpeed"] == 0.75

    # Explicit pause via chat
    chat_pause = client.post("/api/classroom/chat", json={"sessionId": sid, "pageId": pid, "prompt": "Khoan."})
    assert chat_pause.status_code == 200
    assert chat_pause.json()["handledDirectly"] is True
    assert chat_pause.json()["timeline"]["status"] == "paused"

    # Seek & stop via REST controls
    seek = client.post("/api/teaching/seek", json={"sessionId": sid, "pageId": pid, "segmentIndex": 2})
    assert seek.status_code == 200
    assert seek.json()["timeline"]["currentSegmentIndex"] == 2

    stop = client.post("/api/teaching/stop", json={"sessionId": sid, "pageId": pid})
    assert stop.status_code == 200
    assert stop.json()["timeline"]["status"] == "stopped"


def test_interruption_classifier_variants():
    assert classify_interruption("Khoan", has_active_presentation=True) is InterruptionKind.EXPLICIT_PAUSE
    assert classify_interruption("Dừng lại để mình đọc", has_active_presentation=True) is InterruptionKind.EXPLICIT_PAUSE
    assert classify_interruption("Tiếp tục đi", has_active_presentation=True) is InterruptionKind.RESUME
    assert classify_interruption("Bỏ qua phần này", has_active_presentation=True) is InterruptionKind.SKIP_SEGMENT
    assert classify_interruption("Quay lại đồ thị vừa rồi", has_active_presentation=True) is InterruptionKind.PREVIOUS_SEGMENT
    assert classify_interruption("Tại sao lại chia cho h?", has_active_presentation=True) is InterruptionKind.TEMPORARY_CLARIFICATION
    assert classify_interruption("Cho ví dụ dễ hơn đi", has_active_presentation=True) is InterruptionKind.REPEAT_SIMPLER

    # Domain academic questions must NEVER be hijacked as playback commands
    for domain_q in (
        "Tăng tốc độ xe từ 10 m/s lên 20 m/s thì gia tốc bằng bao nhiêu?",
        "Giải thích thuật toán skip list",
        "Nếu vật lùi lại 2 mét thì độ dịch chuyển là bao nhiêu?",
    ):
        kind = classify_interruption(domain_q, has_active_presentation=True, is_playing=True)
        assert kind is InterruptionKind.TEMPORARY_CLARIFICATION

    # Inactive/stopped/completed timeline must NOT hijack "Tiếp tục"
    assert classify_interruption("Tiếp tục đi", has_active_presentation=False) is InterruptionKind.NONE


def test_fenced_auto_advance_blocks_stale_timer_after_pause(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "fenced.db")
    sid, pid, _ = _setup_lesson_with_steps(db)
    director = TeachingDirector(db)
    tl = asyncio.run(director.sync_from_lecture(sid, pid, auto_play=True))
    assert tl is not None
    stale_gen = tl.generation_id

    # Pause rotates generation_id
    asyncio.run(director.pause(sid, pid, reason="manual_pause"))

    # Stale client timer tick with old generation_id must NOT advance segment
    after_stale = asyncio.run(
        director.next_segment(sid, pid, auto_advance=True, expected_generation_id=stale_gen, expected_segment_index=0)
    )
    assert after_stale is not None
    assert after_stale.status == "paused"
    assert after_stale.current_segment_index == 0

