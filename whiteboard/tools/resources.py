"""Research, document search, workspace skills, and math verification handlers."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

from whiteboard.agent_skills import load_skill_catalog as _load_skill_catalog
from whiteboard.agent_skills import read_skill_document
from whiteboard.math_sandbox import run_math_sandbox
from whiteboard.web_research import fetch_web, search_web

if TYPE_CHECKING:
    from .executor import ToolCall


async def search_public_sources(call: ToolCall) -> dict[str, Any]:
    args = call.args
    return await search_web(os.environ.get("SEARXNG_URL", "").strip(), args["query"], args.get("language") or "all")


async def read_public_source(call: ToolCall) -> dict[str, Any]:
    args = call.args
    return await fetch_web(args["url"])


async def verify_math_python(call: ToolCall) -> dict[str, Any]:
    args = call.args
    code = str(args.get("code") or "")
    res = await run_math_sandbox(code)
    if args.get("purpose"):
        res["purpose"] = str(args["purpose"])
    return res


async def list_skills(call: ToolCall) -> dict[str, Any]:
    catalog = _load_skill_catalog()
    return {
        "skills": [
            {"name": s["name"], "description": s["description"]}
            for s in catalog.values()
        ]
    }


async def read_skill(call: ToolCall) -> dict[str, Any]:
    args = call.args
    return read_skill_document(args["name"].strip(), args.get("path", "SKILL.md"), args.get("offset", 0))


async def list_documents(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    docs = agent.db.list_documents(agent.session_id)
    return {"ok": True, "documents": docs}


async def search_documents(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    query = str(args.get("query") or "").strip()
    if not query:
        return {"ok": False, "error": "query không được để trống."}
    results = agent.db.search_documents(agent.session_id, query)
    return {"ok": True, "query": query, "results": results[:12]}


HANDLERS = {
    "search_web": search_public_sources,
    "fetch_web": read_public_source,
    "verify_math_python": verify_math_python,
    "list_skills": list_skills,
    "read_skill": read_skill,
    "list_documents": list_documents,
    "search_documents": search_documents,
}
