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
    return {"ok": True, "documents": docs[:30], "totalDocuments": len(docs)}


async def search_documents(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    query = str(args.get("query") or "").strip()
    if "pageStart" in args or "pageEnd" in args:
        document_id = args.get("documentId") or call.turn.get("documentId")
        if call.turn.get("documentScope") and call.turn.get("documentId") not in (None, document_id):
            return {"ok": False, "error": "Phạm vi trang đang học thuộc một PDF khác."}
        if not document_id:
            documents = agent.db.list_documents(agent.session_id)
            if len(documents) == 1:
                document_id = documents[0]["id"]
        document = agent.db.get_document(document_id, session_id=agent.session_id) if document_id else None
        if not document:
            return {"ok": False, "error": "Cần ID của PDF thuộc phiên học đang mở."}
        first = args.get("pageStart", args.get("pageEnd", 1))
        last = args.get("pageEnd", first)
        if type(first) is not int or type(last) is not int or not 1 <= first <= last <= document["pageCount"]:
            return {"ok": False, "error": f"Phạm vi phải nằm trong 1–{document['pageCount']}."}
        raw_offset = args.get("offset", 0)
        offset = max(0, int(raw_offset)) if isinstance(raw_offset, int) and not isinstance(raw_offset, bool) else 0
        raw_limit = args.get("limit", 900)
        limit = max(100, min(4000, int(raw_limit))) if isinstance(raw_limit, int) and not isinstance(raw_limit, bool) else 900
        batch_end = min(last, first + 5)
        pages = []
        for page_number in range(first, batch_end + 1):
            texts = document["extractedText"]
            source = (texts[page_number - 1] or "").strip() if page_number <= len(texts) else ""
            total_length = len(source)
            if query:
                position = source.lower().find(query.lower())
                start = max(0, position - 180) if position >= 0 else 0
                end = min(total_length, start + limit)
                query_found: bool | None = position >= 0
            else:
                start = min(offset, total_length) if first == batch_end else 0
                end = min(total_length, start + limit)
                query_found = None
            complete = bool(source) and start == 0 and end >= total_length
            next_offset = end if end < total_length else None
            pages.append({
                "pageNumber": page_number,
                "text": source[start:end],
                "offset": start,
                "endOffset": end,
                "totalLength": total_length,
                "nextOffset": next_offset,
                "complete": complete,
                "textAvailable": bool(source),
                "queryFound": query_found,
                "truncated": start > 0 or end < total_length,
                "retrievalType": "snippet" if query else ("full_page" if complete else "partial_page"),
            })
        return {
            "ok": True, "documentId": document_id, "filename": document["filename"], "pages": pages,
            "nextPage": batch_end + 1 if batch_end < last else None,
        }
    if not query:
        return {"ok": False, "error": "query không được để trống."}
    results = agent.db.search_documents(agent.session_id, query, document_id=args.get("documentId"))
    return {
        "ok": True, "query": query,
        "results": [{**result, "matches": result["matches"][:8]} for result in results[:8]],
    }


HANDLERS = {
    "search_web": search_public_sources,
    "fetch_web": read_public_source,
    "verify_math_python": verify_math_python,
    "list_skills": list_skills,
    "read_skill": read_skill,
    "list_documents": list_documents,
    "search_documents": search_documents,
}
