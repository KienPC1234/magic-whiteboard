"""Render bounded scientific datasets into PNG board assets."""

from io import BytesIO
from threading import Lock
from typing import Any

_render_lock = Lock()
MAX_GRID_SIDE = 64


def render_python_figure(spec: dict[str, Any]) -> tuple[bytes, int, int]:
    import numpy as np
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    rows = spec["values"]
    if not 2 <= len(rows) <= MAX_GRID_SIDE:
        raise ValueError("Lưới cần có từ 2 đến 64 hàng.")
    columns = len(rows[0])
    if not 2 <= columns <= MAX_GRID_SIDE or any(len(row) != columns for row in rows):
        raise ValueError("Các hàng cần có cùng số cột, từ 2 đến 64.")
    values = np.asarray(rows, dtype=float)
    x = np.asarray(spec.get("x", range(columns)), dtype=float)
    y = np.asarray(spec.get("y", range(len(rows))), dtype=float)
    if x.size != columns or y.size != len(rows):
        raise ValueError("Số tọa độ trục phải khớp số cột và số hàng.")
    if not all(np.isfinite(array).all() and np.max(np.abs(array)) <= 1e100 for array in (x, y, values)):
        raise ValueError("Dữ liệu và tọa độ phải là số hữu hạn trong phạm vi hỗ trợ.")
    if (np.diff(x) <= 0).any() or (np.diff(y) <= 0).any():
        raise ValueError("Tọa độ trên mỗi trục phải tăng dần.")

    kind = spec["kind"]
    with _render_lock:
        figure = Figure(figsize=(7.2, 4.8), dpi=160, layout="constrained", facecolor="white")
        canvas = FigureCanvasAgg(figure)
        axes = figure.add_subplot(projection="3d" if kind == "surface" else None)
        if kind == "surface":
            grid_x, grid_y = np.meshgrid(x, y)
            field = axes.plot_surface(grid_x, grid_y, values, cmap="viridis")
            axes.set_zlabel(str(spec.get("valueLabel", ""))[:80], parse_math=False)
        elif kind == "contour":
            field = axes.contourf(x, y, values, levels=14, cmap="viridis")
        else:
            field = axes.pcolormesh(x, y, values, shading="nearest", cmap="viridis")
        colorbar = figure.colorbar(field, ax=axes, shrink=0.78)
        colorbar.set_label(str(spec.get("valueLabel", ""))[:80], parse_math=False)
        axes.set_xlabel(str(spec.get("xLabel", ""))[:80], parse_math=False)
        axes.set_ylabel(str(spec.get("yLabel", ""))[:80], parse_math=False)
        axes.set_title(str(spec["title"])[:120], parse_math=False)
        buffer = BytesIO()
        canvas.print_png(buffer)
        width, height = canvas.get_width_height()
    return buffer.getvalue(), width, height
