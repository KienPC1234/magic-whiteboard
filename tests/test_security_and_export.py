"""Unit tests for security helpers, color parsing, offline KaTeX export, and agent snapshot state."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from whiteboard.context import is_local_host_header, is_local_origin
from whiteboard.lecture_export import export_lecture_html
from whiteboard.models import LectureInfo, LectureStep
from whiteboard.pdf_service import parse_color_rgba
from whiteboard.server import app


def test_is_local_origin_blocks_prefix_spoofing() -> None:
    assert is_local_origin(None) is True
    assert is_local_origin("http://127.0.0.1:8765") is True
    assert is_local_origin("http://localhost:5173") is True
    assert is_local_origin("http://[::1]:8765") is True
    assert is_local_origin("http://localhost.attacker.com") is False
    assert is_local_origin("http://127.0.0.1.attacker.com:8765") is False
    assert is_local_origin("file:///etc/passwd") is False
    assert is_local_origin("javascript:alert(1)") is False


def test_is_local_host_header() -> None:
    assert is_local_host_header("127.0.0.1:8765") is True
    assert is_local_host_header("localhost:8765") is True
    assert is_local_host_header("[::1]:8765") is True
    assert is_local_host_header("evil.com:8765") is False


def test_parse_color_rgba() -> None:
    rgb, alpha = parse_color_rgba("rgba(251, 146, 60, 0.22)")
    assert abs(rgb[0] - 251 / 255) < 1e-6
    assert abs(rgb[1] - 146 / 255) < 1e-6
    assert abs(rgb[2] - 60 / 255) < 1e-6
    assert abs(alpha - 0.22) < 1e-6

    rgb2, alpha2 = parse_color_rgba("#2563eb")
    assert abs(rgb2[0] - 0x25 / 255) < 1e-6
    assert abs(rgb2[2] - 0xEB / 255) < 1e-6
    assert alpha2 == 1.0


def test_export_lecture_html_prefers_local_katex(tmp_path: Path, monkeypatch) -> None:
    import whiteboard.lecture_export as le

    monkeypatch.setattr(le, "EXPORTS_DIR", tmp_path)
    lec = LectureInfo(
        id="lec_test",
        sessionId="sess_test",
        pageId="page_test",
        title="Đạo hàm cơ bản",
        subject="Toán học",
        summary="Tóm tắt bài học",
    )
    step = LectureStep(
        id="st_1",
        lectureId="lec_test",
        stepId="step-01",
        indexOrder=0,
        title="Ý nghĩa hình học",
        narration="Hệ số góc tiếp tuyến tại điểm x₀.",
        formulas=["f'(x) = \\lim_{h \\to 0} \\frac{f(x+h)-f(x)}{h}"],
    )
    out = export_lecture_html(lec, [step], [])
    html_text = out.read_text(encoding="utf-8")
    assert "katex.min.css" in html_text
    assert "file:///" in html_text
    assert "Đạo hàm cơ bản" in html_text


def test_svg_upload_rejected() -> None:
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    resp = client.post(
        "/api/documents/import",
        files={"file": ("xss.svg", b"<svg onload=alert(1)></svg>", "image/svg+xml")},
    )
    assert resp.status_code == 400


def test_invalid_base64_screenshot_returns_400() -> None:
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    resp = client.post(
        "/api/screenshot",
        json={"dataUrl": "data:image/png;base64,!!!not-valid-base64!!!"},
    )
    assert resp.status_code == 400


def test_spoofed_origin_blocked() -> None:
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    resp = client.post(
        "/api/screenshot",
        headers={"Origin": "http://localhost.attacker.com"},
        json={"dataUrl": "data:image/png;base64,AAAA"},
    )
    assert resp.status_code == 403
