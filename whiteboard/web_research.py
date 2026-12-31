"""Read-only public web research for the classroom tutor."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

MAX_BODY = 1_000_000
TEXT_LIMIT = 10_000
HEADERS = {"User-Agent": "MagicBoard/1.0 (educational web reader)", "Accept-Encoding": "identity"}


class PageText(HTMLParser):
    ignored = frozenset({"script", "style", "noscript", "template", "nav", "footer", "aside", "svg"})
    blocks = frozenset({"article", "main", "section", "div", "p", "br", "li", "tr", "pre", "h1", "h2", "h3", "h4"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text: list[str] = []
        self.title: list[str] = []
        self.skip: list[str] = []
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in self.ignored:
            self.skip.append(tag)
        elif tag == "title" and not self.skip:
            self.in_title = True
        elif not self.skip and tag in self.blocks:
            self.text.append("\n")
        elif not self.skip and tag in {"td", "th"}:
            self.text.append("  ")

    def handle_endtag(self, tag: str) -> None:
        if self.skip:
            if self.skip[-1] == tag:
                self.skip.pop()
        elif tag == "title":
            self.in_title = False
        elif tag in self.blocks:
            self.text.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            (self.title if self.in_title else self.text).append(data)


def public_url(value: str) -> httpx.URL:
    parts = urlsplit(value)
    if (
        parts.scheme not in {"http", "https"} or not parts.hostname or "@" in parts.netloc
        or parts.port not in {None, 443 if parts.scheme == "https" else 80}
        or any(c.isspace() or ord(c) < 32 or c == "\\" for c in value)
    ):
        raise ValueError("A public HTTP(S) URL without credentials is required.")
    return httpx.URL(value).copy_with(fragment=None)


async def resolve_public(host: str, port: int) -> str:
    addresses = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ips = [ipaddress.ip_address(address[4][0]) for address in addresses]
    if not ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in ips):
        raise ValueError("The page must resolve to public internet addresses.")
    return str(next((ip for ip in ips if ip.version == 4), ips[0]))


async def read_body(response: httpx.Response) -> bytes:
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise ValueError("The source did not return an uncompressed response.")
    body = bytearray()
    async for chunk in response.aiter_bytes(chunk_size=65536):
        body.extend(chunk)
        if len(body) > MAX_BODY:
            raise ValueError("The source exceeds the reader's 1 MB response limit.")
    return bytes(body)


async def fetch_web(value: str) -> dict:
    try:
        async with asyncio.timeout(12):
            url = public_url(value)
            for _ in range(4):
                host = url.raw_host.decode("ascii")
                address = await resolve_public(host, url.port or (443 if url.scheme == "https" else 80))
                # Connect to the verified IP while preserving the site's TLS identity and HTTP host.
                async with (
                    httpx.AsyncClient(trust_env=False, timeout=6.0) as client,
                    client.stream(
                        "GET", url.copy_with(host=address),
                        headers={**HEADERS, "Host": url.netloc.decode("ascii"), "Accept": "text/html, text/plain"},
                        extensions={"sni_hostname": host},
                    ) as response,
                ):
                    if response.is_redirect and "location" in response.headers:
                        url = public_url(str(url.join(response.headers["location"])))
                        continue
                    response.raise_for_status()
                    media_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    if media_type not in {"text/html", "text/plain", "application/xhtml+xml"}:
                        raise ValueError("This reader supports HTML and plain text pages.")
                    raw = await read_body(response)
                    page = raw.decode(response.encoding or "utf-8", errors="replace")
                title = ""
                if media_type != "text/plain":
                    parser = PageText()
                    parser.feed(page)
                    parser.close()
                    page = "\n".join(line for raw_line in "".join(parser.text).split("\n")
                                     if (line := " ".join(raw_line.split())))
                    title = " ".join("".join(parser.title).split())[:200]
                if not page.strip():
                    raise ValueError("No readable text was found in the HTTP response.")
                return {"ok": True, "url": str(url), "title": title, "text": page[:TEXT_LIMIT],
                        "truncated": len(page) > TEXT_LIMIT}
            raise ValueError("Too many redirects.")
    except (ValueError, LookupError, httpx.InvalidURL) as exc:
        return {"ok": False, "error": str(exc)}
    except httpx.HTTPStatusError as exc:
        return {"ok": False, "error": f"The source returned HTTP {exc.response.status_code}."}
    except (OSError, TimeoutError, httpx.RequestError):
        return {"ok": False, "error": "The page could not be reached within the reader's limits."}


async def search_web(base_url: str, query: str, language: str = "all") -> dict:
    if not base_url:
        return {"ok": False, "error": "Web search requires SEARXNG_URL in the MagicBoard server environment."}
    if not query.strip() or len(query) > 320:
        return {"ok": False, "error": "Send a search query between 1 and 320 characters."}
    if not re.fullmatch(r"(?:all|[a-z]{2,3}(?:-[A-Z]{2})?)", language):
        return {"ok": False, "error": "Use 'all' or a language such as vi or en."}
    try:
        async with (
            asyncio.timeout(12),
            httpx.AsyncClient(trust_env=False, timeout=8.0) as client,
            client.stream(
                "GET", base_url.rstrip("/") + "/search", headers=HEADERS,
                params={"q": query, "format": "json", "language": language, "safesearch": 1},
            ) as response,
        ):
            response.raise_for_status()
            payload = json.loads(await read_body(response))
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise TypeError("Expected a SearXNG results list.")
        results = []
        seen = set()
        for item in payload["results"]:
            if not isinstance(item, dict):
                continue
            try:
                url = str(public_url(str(item.get("url") or "")))
            except (ValueError, httpx.InvalidURL):
                continue
            if url in seen:
                continue
            seen.add(url)
            results.append({"url": url, "title": str(item.get("title") or "")[:200],
                            "snippet": str(item.get("content") or "")[:460]})
            if len(results) >= 5:
                break
        return {"ok": True, "results": results}
    except httpx.HTTPStatusError as exc:
        return {"ok": False, "error": f"SearXNG returned HTTP {exc.response.status_code}. Check that JSON search is enabled."}
    except (TimeoutError, httpx.TimeoutException):
        return {"ok": False, "error": "SearXNG did not respond in time. Check whether the configured server is reachable."}
    except httpx.RequestError:
        return {"ok": False, "error": "Could not connect to the configured SearXNG server. Check the address and network connection."}
    except (ValueError, TypeError, httpx.InvalidURL):
        return {"ok": False, "error": "Could not read a valid SearXNG search response."}
