"""Regression checks for native simulation presets and the state available to chat."""

import asyncio
from pathlib import Path

from whiteboard.agent_manager import PersistentAgentSession
from whiteboard.db import WhiteboardDB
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
