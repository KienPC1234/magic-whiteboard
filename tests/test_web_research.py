from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import httpx

from whiteboard import web_research
from whiteboard.agent_policy import initial_tool_groups


def mock_http(monkeypatch, handler):
    client = httpx.AsyncClient
    monkeypatch.setattr(
        web_research.httpx, "AsyncClient",
        lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs),
    )


def test_search_routes_only_relevant_requests(monkeypatch):
    assert "research" in initial_tool_groups("Tra cứu nguồn chính thức IELTS.", {})
    assert "research" in initial_tool_groups("Đọc https://example.org.", {})
    assert "research" not in initial_tool_groups("Số nguyên tố là gì?", {})

    def handler(request):
        assert request.url.path == "/search"
        assert request.url.params["format"] == "json"
        assert request.url.params["language"] == "vi"
        source = {"url": "https://example.org/a", "title": "Nguồn", "content": "Tóm tắt"}
        return httpx.Response(200, json={"results": [source, source, {"url": "file:///bad"}]})

    mock_http(monkeypatch, handler)
    result = asyncio.run(web_research.search_web("http://127.0.0.1:8080", "tiêu chí IELTS", "vi"))
    assert result == {"ok": True, "results": [{"url": "https://example.org/a", "title": "Nguồn", "snippet": "Tóm tắt"}]}


def test_fetch_validates_redirect_before_connecting(monkeypatch):
    requests = []

    async def resolve(host, port):
        if host == "example.org":
            return "93.184.216.34"
        return await real_resolve(host, port)

    real_resolve = web_research.resolve_public
    monkeypatch.setattr(web_research, "resolve_public", resolve)

    def handler(request):
        requests.append(request)
        return httpx.Response(302, headers={"Location": "http://127.0.0.1/"})

    mock_http(monkeypatch, handler)
    result = asyncio.run(web_research.fetch_web("https://example.org/"))
    assert result["ok"] is False
    assert len(requests) == 1
    assert requests[0].url.host == "93.184.216.34"
    assert requests[0].headers["host"] == requests[0].extensions["sni_hostname"] == "example.org"


def test_search_distinguishes_empty_results_from_wrong_response(monkeypatch):
    payloads = iter([{"results": []}, []])
    mock_http(monkeypatch, lambda _: httpx.Response(200, json=next(payloads)))
    assert asyncio.run(web_research.search_web("http://localhost", "IELTS")) == {"ok": True, "results": []}
    assert not asyncio.run(web_research.search_web("http://localhost", "IELTS"))["ok"]


def test_fetch_extracts_readable_text(monkeypatch):
    monkeypatch.setattr(web_research, "resolve_public", AsyncMock(return_value="93.184.216.34"))
    mock_http(monkeypatch, lambda _: httpx.Response(
        200, headers={"Content-Type": "text/html; charset=utf-8"},
        text=("<title>Đọc bảng</title><nav>Menu <svg><title>Menu icon</title></svg></nav>"
              "<script>hidden()</script><main><p>Đọc <b>số liệu</b>.</p></main>"),
    ))
    result = asyncio.run(web_research.fetch_web("https://example.org/"))
    assert result == {"ok": True, "url": "https://example.org/", "title": "Đọc bảng",
                      "text": "Đọc số liệu.", "truncated": False}
