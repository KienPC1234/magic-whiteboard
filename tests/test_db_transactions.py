"""Focused tests for database migrations, atomic batching, conflict-aware undo/redo, and pending prompts."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from whiteboard.db import WhiteboardDB
from whiteboard.models import (
    BatchActionItem,
    ElementCreate,
    ElementPatch,
    QuestionCreate,
)


def _read_raw_element(db_path: Path, element_id: str) -> tuple[int, int, dict]:
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(
            "SELECT revision, deleted, data_json FROM elements WHERE id = ?",
            (element_id,),
        ).fetchone()
        assert row is not None, f"Element {element_id} missing from DB"
        return int(row[0]), int(row[1]), json.loads(row[2])
    finally:
        conn.close()


def _make_db(tmp_path: Path) -> tuple[WhiteboardDB, Path]:
    db_path = tmp_path / "test_whiteboard.db"
    return WhiteboardDB(db_path=db_path), db_path


def test_redo_branch_invalidation_same_author(tmp_path: Path) -> None:
    db, _ = _make_db(tmp_path)
    sess = db.create_session("Redo test")
    page_id = sess.activePageId
    assert page_id is not None

    el = db.add_element(sess.id, page_id, ElementCreate(type="text", author="student", content="A", x=0, y=0))
    db.update_element(el.id, ElementPatch(content="B"), author="student")
    assert db.get_element(el.id).content == "B"

    undone = db.undo_last(sess.id, author="student", page_id=page_id)
    assert undone is not None
    assert db.get_element(el.id).content == "A"

    db.update_element(el.id, ElementPatch(content="C"), author="student")
    assert db.get_element(el.id).content == "C"

    # Redo of B must be invalidated by C
    redone = db.redo_last(sess.id, author="student", page_id=page_id)
    assert redone is None
    assert db.get_element(el.id).content == "C"


def test_redo_branch_invalidation_cross_author_same_element(tmp_path: Path) -> None:
    db, _ = _make_db(tmp_path)
    sess = db.create_session("Cross author redo")
    page_id = sess.activePageId
    assert page_id is not None

    el = db.add_element(sess.id, page_id, ElementCreate(type="text", author="student", content="init", x=10))
    db.update_element(el.id, ElementPatch(content="student_B"), author="student")
    db.undo_last(sess.id, author="student", page_id=page_id)
    assert db.get_element(el.id).content == "init"

    db.update_element(el.id, ElementPatch(content="agent_C"), author="agent")
    assert db.get_element(el.id).content == "agent_C"

    redone = db.redo_last(sess.id, author="student", page_id=page_id)
    assert redone is None
    assert db.get_element(el.id).content == "agent_C"


def test_conflict_aware_selective_undo_preserves_other_author_field(tmp_path: Path) -> None:
    db, _ = _make_db(tmp_path)
    sess = db.create_session("Selective undo")
    page_id = sess.activePageId
    assert page_id is not None

    el = db.add_element(sess.id, page_id, ElementCreate(type="text", author="student", x=10, y=20, content="orig"))
    db.update_element(el.id, ElementPatch(x=100), author="student")
    db.update_element(el.id, ElementPatch(content="AI explained"), author="agent")

    res = db.undo_last(sess.id, author="student", page_id=page_id)
    assert res is not None
    assert res["conflicts"] == []
    assert el.id in res["affectedIds"]

    live = db.get_element(el.id)
    assert live is not None
    assert live.x == 10
    assert live.content == "AI explained"


def test_same_field_conflict_reports_conflict_and_preserves_later_value(tmp_path: Path) -> None:
    db, _ = _make_db(tmp_path)
    sess = db.create_session("Conflict undo")
    page_id = sess.activePageId
    assert page_id is not None

    el = db.add_element(sess.id, page_id, ElementCreate(type="text", author="student", x=0, content="orig"))
    db.update_element(el.id, ElementPatch(x=10), author="student")
    db.update_element(el.id, ElementPatch(x=50), author="agent")

    res = db.undo_last(sess.id, author="student", page_id=page_id)
    assert res is not None
    assert el.id in res["skippedIds"]
    assert any(c["elementId"] == el.id and c["field"] == "x" and c["reason"] == "modified_by_later_transaction" for c in res["conflicts"])

    live = db.get_element(el.id)
    assert live is not None
    assert live.x == 50


def test_legacy_snapshot_without_changed_fields(tmp_path: Path) -> None:
    db, db_path = _make_db(tmp_path)
    sess = db.create_session("Legacy snapshot")
    page_id = sess.activePageId
    assert page_id is not None

    el = db.add_element(sess.id, page_id, ElementCreate(type="text", author="student", x=5, content="v1"))
    before = el.model_dump()
    updated = db.update_element(el.id, ElementPatch(x=25), author="student", record_transaction=False)
    after = updated.model_dump()
    db.update_element(el.id, ElementPatch(content="v2"), author="agent")

    conn = sqlite3.connect(str(db_path))
    try:
        legacy_snap = [{"id": el.id, "before": before, "beforeDeleted": False, "after": after, "afterDeleted": False}]
        conn.execute(
            "INSERT INTO transactions (id, session_id, page_id, author, label, snapshot_json, undone, created_at) VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
            ("tx_legacy_1", sess.id, page_id, "student", "legacy_update", json.dumps(legacy_snap), before["createdAt"]),
        )
        conn.commit()
    finally:
        conn.close()

    res = db.undo_last(sess.id, author="student", page_id=page_id)
    assert res is not None
    assert res["transactionId"] == "tx_legacy_1"
    live = db.get_element(el.id)
    assert live is not None
    assert live.x == 5
    assert live.content == "v2"


def test_monotonic_revisions_across_all_ops(tmp_path: Path) -> None:
    db, db_path = _make_db(tmp_path)
    sess = db.create_session("Revisions")
    page_id = sess.activePageId
    assert page_id is not None

    revs: list[int] = []

    el = db.add_element(sess.id, page_id, ElementCreate(type="text", author="student", content="r1"))
    col_r, _, data = _read_raw_element(db_path, el.id)
    assert col_r == data["revision"] == 1
    revs.append(col_r)

    db.update_element(el.id, ElementPatch(content="r2"), author="student")
    col_r, _, data = _read_raw_element(db_path, el.id)
    assert col_r == data["revision"]
    revs.append(col_r)

    db.apply_batch_atomic(
        sess.id,
        page_id,
        [BatchActionItem(op="update", id=el.id, patch=ElementPatch(content="r3"))],
        author="agent",
    )
    col_r, _, data = _read_raw_element(db_path, el.id)
    assert col_r == data["revision"]
    revs.append(col_r)

    db.delete_element(el.id, author="student")
    col_r, deleted, data = _read_raw_element(db_path, el.id)
    assert deleted == 1
    assert col_r == data["revision"]
    revs.append(col_r)

    db.undo_last(sess.id, author="student", page_id=page_id)
    col_r, deleted, data = _read_raw_element(db_path, el.id)
    assert deleted == 0
    assert col_r == data["revision"]
    revs.append(col_r)

    db.redo_last(sess.id, author="student", page_id=page_id)
    col_r, deleted, data = _read_raw_element(db_path, el.id)
    assert deleted == 1
    assert col_r == data["revision"]
    revs.append(col_r)

    assert revs == sorted(revs) and len(set(revs)) == len(revs), f"Revisions not strictly monotonic: {revs}"


def test_deleted_object_restoration_via_undo(tmp_path: Path) -> None:
    db, _ = _make_db(tmp_path)
    sess = db.create_session("Restore deleted")
    page_id = sess.activePageId
    assert page_id is not None

    el = db.add_element(sess.id, page_id, ElementCreate(type="formula", author="student", mathSource="x^2+1", x=42, y=84))
    db.delete_element(el.id, author="student")
    assert db.get_elements(page_id) == []

    res = db.undo_last(sess.id, author="student", page_id=page_id)
    assert res is not None
    assert el.id in res["affectedIds"]
    restored = db.get_elements(page_id)
    assert len(restored) == 1
    assert restored[0].id == el.id
    assert restored[0].mathSource == "x^2+1"
    assert restored[0].x == 42


def test_atomic_batch_rollback_first_middle_final(tmp_path: Path) -> None:
    db, _ = _make_db(tmp_path)
    sess = db.create_session("Atomic rollback")
    page_id = sess.activePageId
    assert page_id is not None

    existing = db.add_element(sess.id, page_id, ElementCreate(type="text", author="student", content="keep"))

    # Fail on FIRST action
    with pytest.raises(KeyError):
        db.apply_batch_atomic(
            sess.id,
            page_id,
            [
                BatchActionItem(op="update", id="el_missing", patch=ElementPatch(content="bad")),
                BatchActionItem(op="add", element=ElementCreate(id="el_should_not_exist_1", type="text", content="nope")),
            ],
            transaction_id="tx_fail_first",
        )
    assert db.get_element("el_should_not_exist_1") is None

    # Fail on MIDDLE action
    with pytest.raises(KeyError):
        db.apply_batch_atomic(
            sess.id,
            page_id,
            [
                BatchActionItem(op="add", element=ElementCreate(id="el_should_not_exist_2", type="text", content="temp")),
                BatchActionItem(op="delete", id="el_missing_mid"),
                BatchActionItem(op="update", id=existing.id, patch=ElementPatch(content="mutated")),
            ],
            transaction_id="tx_fail_mid",
        )
    assert db.get_element("el_should_not_exist_2") is None
    assert db.get_element(existing.id).content == "keep"

    # Fail on FINAL action
    with pytest.raises(KeyError):
        db.apply_batch_atomic(
            sess.id,
            page_id,
            [
                BatchActionItem(op="add", element=ElementCreate(id="el_should_not_exist_3", type="text", content="temp")),
                BatchActionItem(op="update", id=existing.id, patch=ElementPatch(content="mutated_final")),
                BatchActionItem(op="answer_question", questionId="q_missing_final", response="done"),
            ],
            transaction_id="tx_fail_final",
        )
    assert db.get_element("el_should_not_exist_3") is None
    assert db.get_element(existing.id).content == "keep"


def test_atomic_batch_idempotency_and_question_answer(tmp_path: Path) -> None:
    db, _ = _make_db(tmp_path)
    sess = db.create_session("Idempotent batch")
    page_id = sess.activePageId
    assert page_id is not None

    q = db.create_question(sess.id, page_id, QuestionCreate(prompt="Explain derivative"))

    actions = [
        {"op": "add", "element": {"id": "el_batch_1", "type": "text", "content": "step 1", "x": 10, "y": 20}},
        {"op": "move", "id": "el_batch_1", "x": 30, "y": 40},
        {"op": "highlight", "id": "el_batch_1"},
        {"op": "focus", "id": "el_batch_1"},
        {"op": "answer_question", "questionId": q.id, "response": "Rate of change"},
    ]

    first = db.apply_batch_atomic(sess.id, page_id, actions, transaction_id="tx_idem_1")
    assert first["ok"] is True
    assert first["deduplicated"] is False
    assert len(first["events"]) == 5

    second = db.apply_batch_atomic(sess.id, page_id, actions, transaction_id="tx_idem_1")
    assert second["ok"] is True
    assert second["deduplicated"] is True
    assert second["results"] == []
    assert second["events"] == []

    el = db.get_element("el_batch_1")
    assert el is not None
    assert (el.x, el.y) == (30, 40)
    questions = db.list_questions(sess.id, status="answered")
    assert len(questions) == 1
    assert questions[0].agentResponse == "Rate of change"


def test_undo_scoped_to_pages_and_sessions(tmp_path: Path) -> None:
    db, _ = _make_db(tmp_path)
    s1 = db.create_session("Session 1")
    p1 = s1.activePageId
    assert p1 is not None
    p2 = db.create_page(s1.id, title="Trang 2").id

    s2 = db.create_session("Session 2")
    s2_p1 = s2.activePageId
    assert s2_p1 is not None

    e1 = db.add_element(s1.id, p1, ElementCreate(type="text", author="student", content="s1p1"))
    e2 = db.add_element(s1.id, p2, ElementCreate(type="text", author="student", content="s1p2"))
    e3 = db.add_element(s2.id, s2_p1, ElementCreate(type="text", author="student", content="s2p1"))

    res = db.undo_last(s1.id, author="student", page_id=p1)
    assert res is not None
    assert res["affectedIds"] == [e1.id]

    assert db.get_elements(p1) == []
    assert [e.id for e in db.get_elements(p2)] == [e2.id]
    assert [e.id for e in db.get_elements(s2_p1)] == [e3.id]


def test_pending_prompts_crud_idempotent_resolve_and_cascade(tmp_path: Path) -> None:
    db, _ = _make_db(tmp_path)
    s1 = db.create_session("Prompts 1")
    s2 = db.create_session("Prompts 2")
    p1 = s1.activePageId
    assert p1 is not None

    pp1 = db.create_pending_prompt(
        s1.id,
        p1,
        request_id="req_1",
        run_id="run_1",
        question="What is the derivative of x^2?",
        hint="Use power rule",
        focus_element_ids=["el_1"],
        context={"step": 1},
    )
    assert pp1["status"] == "waiting"
    assert pp1["focusElementIds"] == ["el_1"]
    assert pp1["context"] == {"step": 1}

    assert db.get_pending_prompt(pp1["id"])["question"] == "What is the derivative of x^2?"
    assert db.get_active_pending_prompt(s1.id)["id"] == pp1["id"]
    assert len(db.list_pending_prompts(s1.id, status="waiting")) == 1

    # Wrong session must not resolve
    assert db.resolve_pending_prompt(pp1["id"], "answered", "2x", session_id=s2.id) is None
    assert db.get_pending_prompt(pp1["id"])["status"] == "waiting"

    # First resolve succeeds
    resolved = db.resolve_pending_prompt(pp1["id"], "answered", "2x", session_id=s1.id)
    assert resolved is not None
    assert resolved["status"] == "answered"
    assert resolved["studentResponse"] == "2x"

    # Double resolve returns None (idempotent single resume)
    assert db.resolve_pending_prompt(pp1["id"], "answered", "3x", session_id=s1.id) is None
    assert db.get_active_pending_prompt(s1.id) is None
    assert db.get_pending_prompt(pp1["id"])["studentResponse"] == "2x"

    # Cascade delete on session deletion
    db.create_pending_prompt(s1.id, p1, "req_2", "run_2", "Next question?")
    assert db.delete_session(s1.id) is True
    assert db.list_pending_prompts(s1.id) == []


def test_persistence_across_db_reopen(tmp_path: Path) -> None:
    db, db_path = _make_db(tmp_path)
    sess = db.create_session("Persist test")
    page_id = sess.activePageId
    assert page_id is not None

    el = db.add_element(sess.id, page_id, ElementCreate(type="text", author="student", content="saved"))
    pp = db.create_pending_prompt(sess.id, page_id, "req_p", "run_p", "Still waiting?")

    # Reopen from disk
    db2 = WhiteboardDB(db_path=db_path)
    el2 = db2.get_element(el.id)
    assert el2 is not None
    assert el2.content == "saved"
    pp2 = db2.get_active_pending_prompt(sess.id)
    assert pp2 is not None
    assert pp2["id"] == pp["id"]
    assert pp2["question"] == "Still waiting?"
