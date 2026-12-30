"""Zero-boilerplate Python helper to push interactive Recharts plots to the Whiteboard.

Example:
    import numpy as np
    from whiteboard.plot_client import push_plot

    x = np.linspace(-3, 3, 120)
    push_plot(
        title="y = x^2 và tiếp tuyến tại x = 1",
        x=x,
        series=[
            {"label": "y = x^2", "values": x**2, "color": "#2563eb"},
            {"label": "y = 2x - 1", "values": 2*x - 1, "color": "#ea580c", "dashed": True},
        ],
    )
"""

from __future__ import annotations

import math
import os
from collections.abc import Iterable
from typing import Any

import httpx

DEFAULT_URL = os.environ.get("WHITEBOARD_URL", "http://127.0.0.1:8765")


def _to_clean_float_list(values: Iterable[Any]) -> list[float | None]:
    out: list[float | None] = []
    for v in values:
        try:
            f = float(v)
            if not math.isfinite(f):
                out.append(None)
            else:
                out.append(round(f, 6))
        except (TypeError, ValueError):
            out.append(None)
    return out


def push_plot(
    title: str,
    x: Iterable[Any],
    series: list[dict[str, Any]],
    *,
    kind: str = "line",
    x_label: str = "x",
    y_label: str = "y",
    note: str = "",
    width: float = 640.0,
    height: float = 380.0,
    session_id: str | None = None,
    page_id: str | None = None,
    base_url: str = DEFAULT_URL,
) -> dict[str, Any]:
    """Send precomputed numeric series from Python (NumPy/SymPy/SciPy) to the active board."""
    clean_x = _to_clean_float_list(x)
    clean_series: list[dict[str, Any]] = []
    for i, s in enumerate(series):
        clean_series.append(
            {
                "key": s.get("key") or f"y{i + 1}",
                "label": s.get("label") or f"y{i + 1}",
                "color": s.get("color"),
                "strokeWidth": s.get("strokeWidth", 2.4),
                "dashed": bool(s.get("dashed", False)),
                "values": _to_clean_float_list([] if s.get("values") is None else s["values"]),
            }
        )

    payload: dict[str, Any] = {
        "title": title,
        "kind": kind,
        "xKey": "x",
        "xLabel": x_label,
        "yLabel": y_label,
        "x": clean_x,
        "series": clean_series,
        "note": note,
        "width": width,
        "height": height,
        "sessionId": session_id,
        "pageId": page_id,
        "author": "agent",
    }
    with httpx.Client(base_url=base_url, timeout=15.0) as client:
        r = client.post("/api/visuals/plot", json=payload)
        r.raise_for_status()
        return r.json()
