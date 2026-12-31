"""Tests for Phase 1-4 core restructuring: math sandbox, unified registry, and learning loop."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from whiteboard.context import SIMULATIONS_DIR
from whiteboard.db import WhiteboardDB
from whiteboard.math_sandbox import run_math_sandbox, validate_sandbox_code
from whiteboard.openai_agent import OpenAICompatAgentSession
from whiteboard.registry import find_simulation_entry, load_simulation_registry
from whiteboard.server import create_app


def test_math_sandbox_sympy_and_security():
    res = asyncio.run(run_math_sandbox("import sympy as sp\nx = sp.Symbol('x')\nresult = sp.integrate(x**2, (x, 0, 3))"))
    assert res["ok"] is True
    assert res["result"] == "9"
    assert res["resultLatex"] == "9"

    # Security: forbidden imports and builtins must be rejected before execution
    assert validate_sandbox_code("import os\nprint(os.getcwd())") is not None
    assert validate_sandbox_code("import subprocess\n") is not None
    assert validate_sandbox_code("open('secret.txt', 'w')") is not None
    assert validate_sandbox_code("().__class__.__bases__") is not None

    blocked = asyncio.run(run_math_sandbox("import os\nresult = os.listdir('.')"))
    assert blocked["ok"] is False


def test_unified_simulation_registry_integrity():
    reg = load_simulation_registry()
    comps = reg.get("components") or []
    assert len(comps) >= 10

    # Native widgets must be discoverable both by exact id and widgetKey
    pend = find_simulation_entry("matter-physics-pendulum")
    assert pend is not None
    assert pend["renderer"] == "native"
    assert pend["widgetKey"] == "matter-physics"

    generic_matter = find_simulation_entry("matter-physics")
    assert generic_matter is not None

    # Every iframe entry must point to an existing HTML file under simulations/
    registry_source = (SIMULATIONS_DIR.parent / "web/src/components/widgets/WidgetRegistry.tsx").read_text(encoding="utf-8")
    widget_map = registry_source.split("const widgets = {", 1)[1].split("\n};", 1)[0]
    native_widgets = set(re.findall(r'^\s*"([^"\n]+)"\s*:', widget_map, re.MULTILINE))
    assert len({item["id"] for item in comps}) == len(comps)
    for item in comps:
        assert item.get("id")
        assert item.get("title")
        assert isinstance(item.get("defaultParams", {}), dict)
        assert all(isinstance(parameter, str) for parameter in item.get("parameters", []))
        assert item.get("renderer") in ("native", "iframe")
        if item["renderer"] == "iframe":
            url = str(item.get("url") or "")
            assert url.startswith("/simulations/")
            fname = url.removeprefix("/simulations/")
            assert (SIMULATIONS_DIR / fname).is_file(), f"Missing simulation file: {fname}"
        else:
            assert item.get("widgetKey", item["url"].removeprefix("native://")) in native_widgets


def test_learning_loop_endpoints_and_memory_sync(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # Isolate DB and memory directory for test
    test_db = WhiteboardDB(tmp_path / "test_learning.db")
    test_mem = tmp_path / "memory"
    monkeypatch.setattr("whiteboard.learning_sync.MEMORY_DIR", test_mem)
    monkeypatch.setattr("whiteboard.server.WhiteboardDB", lambda: test_db)

    app = create_app()
    client = TestClient(app, base_url="http://127.0.0.1:8765")

    # 1. Onboarding profile
    r_prof = client.put(
        "/api/learning/profile",
        json={
            "subjects": ["Toán học", "Vật lý"],
            "preferredStyle": "Trực giác trước, công thức sau",
            "goals": ["Thành thạo Giải tích 1"],
        },
    )
    assert r_prof.status_code == 200
    assert r_prof.json()["profile"]["onboarded"] is True
    assert (test_mem / "learner-profile.md").is_file()
    assert "Thành thạo Giải tích 1" in (test_mem / "learner-profile.md").read_text(encoding="utf-8")

    # 2. Create session & exercise with SymPy expectedSolution
    sess_id = client.post("/api/sessions", json={"title": "Giải tích 1"}).json()["session"]["id"]
    r_ex = client.post(
        "/api/learning/exercises",
        json={
            "sessionId": sess_id,
            "subject": "Toán học",
            "topic": "Đạo hàm cơ bản",
            "bloomLevel": "apply",
            "promptMd": "Tính đạo hàm của $f(x) = x^2 + 3x$",
            "hints": ["Áp dụng quy tắc $(x^n)' = n x^{n-1}$"],
            "expectedSolution": "2*x + 3",
        },
    )
    assert r_ex.status_code == 200
    ex_id = r_ex.json()["exercise"]["id"]

    review_note = "Ghi chú riêng: ôn đạo hàm bằng đồ thị."
    assert client.put("/api/memory/learning-progress.md", json={"content": review_note}).status_code == 200
    ai_note = "Kiểm tra dấu trước khi đạo hàm."

    async def broadcast(_event):
        return None

    agent = OpenAICompatAgentSession(sess_id, test_db, broadcast)
    assert asyncio.run(agent._execute_tool("memory_update", {"filename": "mistakes.md", "content": ai_note}, {}))["ok"]

    # 3. Submit wrong answer, then right equivalent answer
    r_wrong = client.post(f"/api/learning/exercises/{ex_id}/submit", json={"answer": "2*x"})
    assert r_wrong.status_code == 200
    assert r_wrong.json()["exercise"]["verdict"] == "incorrect"
    assert r_wrong.json()["exercise"]["verifiedByPython"] is True

    r_right = client.post(f"/api/learning/exercises/{ex_id}/submit", json={"answer": "3 + 2*x"})
    assert r_right.status_code == 200
    assert r_right.json()["exercise"]["verdict"] == "correct"

    # 4. Wrap up session -> updates mastery, creates review item, syncs markdown
    r_wrap = client.post(
        f"/api/learning/sessions/{sess_id}/wrapup",
        json={"topic": "Đạo hàm cơ bản", "subject": "Toán học", "mistakeNotes": "Chú ý hệ số hằng số"},
    )
    assert r_wrap.status_code == 200
    summary = r_wrap.json()["summary"]
    assert summary["exercisesCorrect"] == 1
    assert summary["mastery"]["level"] >= 2
    review_id = summary["nextReview"]["id"]

    # 5. Complete review -> advances interval
    r_rev = client.post(f"/api/learning/reviews/{review_id}/complete", json={"quality": "good"})
    assert r_rev.status_code == 200
    assert r_rev.json()["item"]["intervalDays"] == 3

    # 6. Dashboard reflects all updated stats
    r_dash = client.get("/api/learning/dashboard")
    assert r_dash.status_code == 200
    dash = r_dash.json()
    assert dash["stats"]["totalTopics"] == 1
    assert dash["stats"]["correctExercises"] == 1
    assert (test_mem / "review-schedule.md").is_file()
    progress = (test_mem / "learning-progress.md").read_text(encoding="utf-8")
    assert "Đạo hàm cơ bản" in progress
    assert review_note in progress
    assert ai_note in (test_mem / "mistakes.md").read_text(encoding="utf-8")
