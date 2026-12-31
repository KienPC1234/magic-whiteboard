from whiteboard.db import WhiteboardDB
from whiteboard.models import ElementCreate, ElementPatch
from whiteboard.replay import page_replay


def test_long_page_replay_reconstructs_atomic_edits_and_undo_redo(tmp_path):
    db = WhiteboardDB(tmp_path / "board.db")
    session = db.create_session("Replay")
    page_id = session.activePageId
    assert page_id is not None
    second = db.create_page(session.id, activate=False)
    db.add_element(session.id, second.id, ElementCreate(type="text", content="Other page"))
    db.apply_batch_atomic(session.id, page_id, [
        {"op": "add", "element": {"id": f"text_{i}", "type": "text", "content": str(i)}}
        for i in range(2_100)
    ])
    stroke = db.add_element(session.id, page_id, ElementCreate(type="stroke", points=[[1, 2, 0.5], [3, 4, 0.6]]))
    moved = db.apply_batch_atomic(session.id, page_id, [
        {"op": "update", "id": "text_0", "patch": {"x": 30, "meta": {"color": "blue"}}},
        {"op": "update", "id": stroke.id, "patch": {"points": [[2, 3, 0.5], [4, 5, 0.6]]}},
    ], author="student")
    db.delete_element("text_1", author="agent")
    assert db.undo_last(session.id, author="student", page_id=page_id)
    assert db.redo_last(session.id, author="student", page_id=page_id)

    replay = page_replay(db, session.id, page_id)
    assert replay["status"] == "complete"
    frames = replay["frames"]
    assert len(frames) == 6
    assert frames[0]["count"] == 2_100
    assert frames[2]["transactionId"] == moved["transactionId"]
    assert frames[2]["count"] == 2
    assert frames[3]["changes"] == {"text_1": None}
    assert frames[4]["eventType"] == "transaction_undone"
    assert frames[4]["changes"][stroke.id]["points"] == stroke.points
    assert frames[5]["eventType"] == "transaction_redone"
    assert frames[5]["changes"]["text_0"]["x"] == 30

    reconstructed = {}
    for frame in frames:
        for key, value in frame["changes"].items():
            if value is None:
                reconstructed.pop(key)
            else:
                reconstructed[key] = value
    assert reconstructed == {element.id: element.model_dump() for element in db.get_elements(page_id)}
    assert replay["elements"] == [element.model_dump() for element in db.get_elements(page_id)]
    assert len(page_replay(db, session.id, second.id)["elements"]) == 1


def test_legacy_undo_without_effects_returns_persisted_board(tmp_path):
    db = WhiteboardDB(tmp_path / "legacy.db")
    session = db.create_session("Legacy")
    page_id = session.activePageId
    assert page_id is not None
    element = db.add_element(session.id, page_id, ElementCreate(type="text", x=4, content="Legacy"))
    db.update_element(element.id, ElementPatch(x=10), author="student")
    db.undo_last(session.id, author="student", page_id=page_id)
    with db._connect() as connection:
        connection.execute("UPDATE events SET payload_json = '{}' WHERE event_type = 'transaction_undone'")

    replay = page_replay(db, session.id, page_id)
    assert replay["status"] == "incomplete"
    assert replay["frames"] == []
    assert replay["elements"][0]["x"] == 4


def test_multi_page_batch_undo_updates_replay_on_every_affected_page(tmp_path):
    db = WhiteboardDB(tmp_path / "board.db")
    session = db.create_session("Two pages")
    first_id = session.activePageId
    assert first_id is not None
    second = db.create_page(session.id, activate=False)
    db.apply_batch_atomic(session.id, first_id, [
        {"op": "add", "element": {"pageId": first_id, "type": "text", "content": "One"}},
        {"op": "add", "element": {"pageId": second.id, "type": "text", "content": "Two"}},
    ])
    undone = db.undo_last(session.id, page_id=first_id)
    assert undone is not None
    assert set(undone["affectedPageIds"]) == {first_id, second.id}
    for page_id in (first_id, second.id):
        replay = page_replay(db, session.id, page_id)
        assert replay["status"] == "complete"
        assert replay["elements"] == []
        assert [frame["eventType"] for frame in replay["frames"]] == ["element_added", "transaction_undone"]
