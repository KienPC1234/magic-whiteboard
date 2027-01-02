"""Regression checks for native simulation presets and the state available to chat."""

import asyncio
from pathlib import Path

import pytest

from whiteboard.agent_manager import PersistentAgentSession
from whiteboard.db import WhiteboardDB
from whiteboard.models import ElementCreate
from whiteboard.openai_agent import OpenAICompatAgentSession


def test_native_presets_can_be_inserted_and_live_controls_reach_both_agents(tmp_path: Path) -> None:
    db = WhiteboardDB(tmp_path / "simulation.db")
    session = db.ensure_default_session()

    async def broadcast(_: dict) -> None:
        pass

    async def run() -> None:
        compat = OpenAICompatAgentSession(session.id, db, broadcast)
        agy = PersistentAgentSession(session.id, db, broadcast, asyncio.get_running_loop())
        context = {"pageId": session.activePageId}

        for preset, widget_key, mode in (
            ("matter-physics-projectile", "matter-physics", "projectile"),
            ("mafs-wave-vector", "mafs-wave", "vector-sum"),
        ):
            result = await compat._execute_tool("add_simulation", {"simKey": preset}, context)
            assert result["ok"], result
            element = db.get_element(result["elementId"])
            assert element is not None
            assert element.content == f"native://{widget_key}"
            assert element.meta["simParams"]["mode"] == mode

        context["activeSimStates"] = {
            "el_projectile": {"simKey": "matter-physics", "gravity": 6.4, "_issuedAt": 123},
            "el_vectors": {"simKey": "mafs-wave", "amplitude": 2.1},
        }
        for prompt in (
            compat._build_context_block("Đọc mô phỏng", context),
            agy.build_context_prompt("Đọc mô phỏng", context, []),
        ):
            assert 'el_projectile' in prompt and '"gravity": 6.4' in prompt
            assert 'el_vectors' in prompt and '"amplitude": 2.1' in prompt
            assert "_issuedAt" not in prompt

    asyncio.run(run())


@pytest.mark.parametrize(("key", "params", "invalid"), [
    ("matter-scene", {
        "bodies": [{"id": "b1", "shape": "circle", "x": 40, "y": 60, "mass": 2}],
        "constraints": [{"bodyA": "b1", "pointB": [80, 100], "kind": "spring"}],
    }, {"bodies": [{"shape": "circle", "x": 0, "y": False}]}),
    ("mafs-scene", {
        "curves": [{"fn": "x^2"}], "points": [{"x": 1, "y": 2}],
        "vectors": [{"to": [1, 2]}], "segments": [{"from": [0, 0], "to": [1, 2]}],
        "circles": [{"center": [1, 2], "radius": 3}], "viewBox": {"x": [-9, 9]},
    }, {"viewBox": {"y": [9, -9]}}),
    ("function-plot", {
        "data": [{"fn": "x^2", "derivative": {"fn": "2*x", "x0": 2}}],
        "xDomain": [-3, 3], "yDomain": [0, 9], "annotations": [{"x": 2, "text": "Tiếp tuyến"}],
    }, {"data": [{"fn": "x +"}]}),
    ("plotly-chart", {
        "data": [{"type": "heatmap", "z": [[1, 2], [3, 4]]}], "layout": {"title": "Nhiệt độ"},
    }, {"data": [{"type": "heatmap", "z": [[1], [3, 4]]}]}),
])
def test_structured_simulation_update_survives_database_reopen(tmp_path, key, params, invalid):
    path = tmp_path / "widgets.db"
    db = WhiteboardDB(path)
    session = db.ensure_default_session()
    events = []

    async def broadcast(event):
        events.append(event)

    async def run():
        agent = OpenAICompatAgentSession(session.id, db, broadcast)
        context = {"pageId": session.activePageId}
        rejected = await agent._execute_tool("add_simulation", {"simKey": key, "params": invalid}, context)
        assert rejected["ok"] is False
        created = await agent._execute_tool("add_simulation", {"simKey": key}, context)
        element_id = created["elementId"]
        initial = db.get_element(element_id)
        result = await agent._execute_tool("set_simulation_params", {
            "elementId": element_id, "expectedRevision": initial.revision, "params": params,
        }, context)
        assert result["ok"] and result["persisted"] and not result["rendered"]
        rejected = await agent._execute_tool("set_simulation_params", {"elementId": element_id, "params": invalid}, context)
        assert rejected["ok"] is False
        stale = await agent._execute_tool("set_simulation_params", {
            "elementId": element_id, "expectedRevision": initial.revision, "params": params,
        }, context)
        assert stale["errorCode"] == "STALE_REVISION"
        saved = WhiteboardDB(path).get_element(element_id)
        stored = saved.meta["simParams"]
        assert saved.revision == initial.revision + 1
        assert stored["title"] == initial.meta["simParams"]["title"]
        for name, value in params.items():
            if name == "viewBox":
                assert stored[name] == {"x": [-9, 9], "y": [-4, 4]}
            else:
                assert stored[name] == value
        assert [event["type"] for event in events].count("element_updated") == 1

    asyncio.run(run())


def test_updating_legacy_simulation_keeps_existing_state(tmp_path):
    db = WhiteboardDB(tmp_path / "legacy.db")
    session = db.ensure_default_session()
    page = session.activePageId
    element = db.add_element(session.id, page, ElementCreate(
        type="simulation", content="/simulations/projectile-motion.html",
        meta={"state": {"angleDeg": 36, "speed": 15}},
    ))

    async def broadcast(_):
        pass

    async def run():
        agent = OpenAICompatAgentSession(session.id, db, broadcast)
        context = {"pageId": page}
        before = await agent._execute_tool("get_simulation_state", {"elementId": element.id}, context)
        assert before["params"] == {"angleDeg": 36, "speed": 15}
        changed = await agent._execute_tool("set_simulation_params", {
            "elementId": element.id, "params": {"angleDeg": 60},
        }, context)
        assert changed["ok"], changed
        assert db.get_element(element.id).meta["simParams"] == {"angleDeg": 60, "speed": 15}

    asyncio.run(run())
