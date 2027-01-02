"""Validation for agent simulation writes. Saved legacy elements are read as-is."""

from __future__ import annotations

import ast
from collections.abc import Callable
from typing import Any

Rule = Callable[[Any], bool]


def number(value: Any) -> bool:
    return type(value) in (int, float) and -1e12 <= value <= 1e12


def text(value: Any) -> bool:
    return isinstance(value, str) and len(value) <= 500


def boolean(value: Any) -> bool:
    return type(value) is bool


def positive(value: Any) -> bool:
    return number(value) and value > 0


def fraction(value: Any) -> bool:
    return number(value) and 0 <= value <= 1


def pair(value: Any) -> bool:
    return isinstance(value, list) and len(value) == 2 and all(map(number, value))


def domain(value: Any) -> bool:
    return pair(value) and value[0] < value[1]


def array(rule: Rule, limit: int) -> Rule:
    return lambda value: isinstance(value, list) and len(value) <= limit and all(map(rule, value))


def choice(*values: str) -> Rule:
    return lambda value: isinstance(value, str) and value in values


def fields(required: str = "", **rules: Rule) -> Rule:
    required_keys = set(required.split())
    return lambda value: (
        isinstance(value, dict)
        and required_keys <= value.keys() <= rules.keys()
        and all(rules[key](item) for key, item in value.items())
    )


def expression(value: Any) -> bool:
    if not isinstance(value, str) or not 0 < len(value.strip()) <= 240:
        return False
    try:
        tree = ast.parse(value.strip().replace("^", "**"), mode="eval")
    except SyntaxError:
        return False
    functions = {"sin", "cos", "tan", "asin", "acos", "atan", "sqrt", "abs", "exp", "log", "log10",
                 "pow", "min", "max", "floor", "ceil", "round"}
    names = functions | {"x", "y", "t", "theta", "pi", "e", "PI", "E"}
    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div,
               ast.Pow, ast.UAdd, ast.USub, ast.Load)
    for node in ast.walk(tree):
        if isinstance(node, allowed):
            continue
        if isinstance(node, ast.Constant) and number(node.value):
            continue
        if isinstance(node, ast.Name) and node.id in names:
            continue
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in functions:
            continue
        return False
    return True


def bounded_json(value: Any, depth: int = 5, remaining: list[int] | None = None) -> bool:
    if remaining is None:
        remaining = [24_000]
    remaining[0] -= 1
    if remaining[0] < 0 or depth < 0:
        return False
    if isinstance(value, list):
        return len(value) <= 8000 and all(bounded_json(item, depth - 1, remaining) for item in value)
    if isinstance(value, dict):
        return len(value) <= 60 and all(
            len(key) <= 80 and key not in {"__proto__", "prototype", "constructor"}
            and bounded_json(item, depth - 1, remaining)
            for key, item in value.items()
        )
    return value is None or number(value) or text(value) or boolean(value)


_BODY = fields(
    "shape x y", id=text, shape=choice("circle", "rect", "polygon"), x=number, y=number,
    radius=positive, w=positive, h=positive, sides=lambda v: type(v) is int and 3 <= v <= 32,
    angle=number, mass=positive, friction=fraction, frictionAir=fraction, restitution=fraction,
    vx=number, vy=number, isStatic=boolean, color=text, label=text,
)
_CONSTRAINT = fields(
    bodyA=text, pointA=pair, bodyB=text, pointB=pair, length=lambda v: number(v) and v >= 0,
    stiffness=fraction, damping=fraction, kind=choice("rod", "spring"), color=text,
)
_STYLE = choice("solid", "dashed")
_CURVE = fields(
    fn=expression, x=expression, y=expression, r=expression,
    fnType=choice("linear", "implicit", "parametric", "polar", "points", "vector"),
    graphType=choice("interval", "polyline", "scatter"), color=text, closed=boolean,
    skipTip=boolean, derivative=fields("fn", fn=expression, x0=number, updateOnMouseMove=boolean),
    secants=array(fields("x0", x0=number, x1=number, updateOnMouseMove=boolean), 20),
    range=domain, points=array(pair, 4000), vector=pair, offset=pair,
)
_COORDS = array(lambda v: v is None or number(v) or text(v), 8000)
_GRID = array(array(lambda v: v is None or number(v), 256), 256)


def function_trace(value: Any) -> bool:
    if not _CURVE(value):
        return False
    required = {
        "linear": {"fn"}, "implicit": {"fn"}, "polar": {"r"}, "parametric": {"x", "y"},
        "points": {"points"}, "vector": {"vector"},
    }
    return required[value.get("fnType", "linear")] <= value.keys()


def plotly_trace(value: Any) -> bool:
    if not isinstance(value, dict) or not value.keys() <= {
        "x", "y", "z", "type", "name", "mode", "marker", "line", "opacity", "text",
        "hoverinfo", "hovertemplate", "colorscale", "showscale", "showlegend", "nbinsx",
        "nbinsy", "histnorm", "histfunc", "fill", "connectgaps", "visible",
    }:
        return False
    kind = value.get("type", "scatter")
    if kind in ("surface", "contour", "heatmap"):
        grid = value.get("z")
        if not _GRID(grid) or not grid or not grid[0] or any(len(row) != len(grid[0]) for row in grid):
            return False
        return all(axis not in value or (_COORDS(value[axis]) and len(value[axis]) == size)
                   for axis, size in (("x", len(grid[0])), ("y", len(grid))))
    if kind not in ("scatter", "scattergl", "scatter3d", "bar", "histogram", "box"):
        return False
    axes = [value[key] for key in ("x", "y", "z") if key in value]
    return bool(axes and all(_COORDS(axis) for axis in axes)
                and len({len(axis) for axis in axes}) == 1
                and (kind != "scatter3d" or len(axes) == 3))


def plotly_layout(value: Any) -> bool:
    return isinstance(value, dict) and value.keys() <= {
        "title", "xaxis", "yaxis", "scene", "margin", "font", "legend", "showlegend", "annotations",
        "shapes", "autosize", "paper_bgcolor", "plot_bgcolor", "hovermode", "dragmode",
        "barmode", "bargap", "template", "coloraxis",
    }


_SCHEMAS: dict[str, dict[str, Rule]] = {
    "matter-scene": {
        "title": text, "gravity": lambda v: number(v) and 0 <= v <= 20,
        **dict.fromkeys(("running", "walls", "showVectors", "showEnergy"), boolean),
        "bodies": array(_BODY, 32), "constraints": array(_CONSTRAINT, 24),
    },
    "mafs-scene": {
        "title": text, "caption": text, "zoom": boolean, "viewBox": fields(x=domain, y=domain),
        "curves": array(fields("fn", fn=expression, color=text, style=_STYLE, weight=positive, label=text), 12),
        "points": array(fields("x y", id=text, x=number, y=number, color=text, label=text, movable=boolean), 24),
        "vectors": array(fields("to", to=pair, color=text, label=text, **{"from": pair}), 16),
        "segments": array(fields("from to", to=pair, color=text, style=_STYLE, weight=positive, **{"from": pair}), 24),
        "circles": array(fields("center radius", center=pair, radius=positive, color=text, fillOpacity=fraction), 12),
    },
    "function-plot": {
        "title": text, "xDomain": domain, "yDomain": domain, "xLabel": text, "yLabel": text,
        "grid": boolean, "disableZoom": boolean, "data": array(function_trace, 16),
        "annotations": array(fields("text", text=text, x=number, y=number), 20),
    },
    "plotly-chart": {"title": text, "data": array(plotly_trace, 16), "layout": plotly_layout},
}


def merge_simulation_params(entry: dict[str, Any], current: dict[str, Any], patch: Any) -> dict[str, Any]:
    """Merge view-box axes and Plotly layout keys. Replace arrays and other values."""
    allowed = set(entry.get("parameters") or ())
    if not isinstance(patch, dict) or not bounded_json(patch):
        raise ValueError("Tham số mô phỏng phải là đối tượng JSON trong giới hạn kích thước.")
    if unknown := patch.keys() - allowed:
        raise ValueError("Tham số không hỗ trợ: " + ", ".join(sorted(unknown)))
    schema = _SCHEMAS.get(str(entry.get("widgetKey")), {})
    for key, value in patch.items():
        if key in schema and not schema[key](value):
            raise ValueError(f"Giá trị không hợp lệ cho {key}. {entry.get('parameterHelp', {}).get(key, '')}".strip())
    merged = {**current, **patch}
    for key in schema.keys() & patch.keys() & {"viewBox", "layout"}:
        previous = current.get(key)
        if isinstance(previous, dict):
            merged[key] = {**previous, **patch[key]}
    widget_key = entry.get("widgetKey")
    if widget_key == "matter-scene" and ({"bodies", "constraints"} & patch.keys()):
        bodies = merged.get("bodies", [])
        if isinstance(bodies, list):
            body_ids = [body["id"] for body in bodies if isinstance(body, dict) and body.get("id")]
            if len(body_ids) != len(set(body_ids)):
                raise ValueError("Mỗi vật trong mô phỏng phải có ID riêng.")
            id_set = set(body_ids)
        else:
            id_set = set()
        constraints = merged.get("constraints", [])
        if isinstance(constraints, list):
            for index, constraint in enumerate(constraints, 1):
                if not isinstance(constraint, dict):
                    raise ValueError(f"Liên kết {index} không hợp lệ.")  # noqa: TRY004 - caller catches ValueError for tool errors.
                for side in ("A", "B"):
                    body_id = constraint.get(f"body{side}")
                    has_point = f"point{side}" in constraint and constraint[f"point{side}"] is not None
                    if body_id is not None and body_id not in id_set:
                        raise ValueError(
                            f"Liên kết {index} tham chiếu vật '{body_id}' không còn tồn tại ở đầu {side}. "
                            "Hãy giữ vật đó hoặc cập nhật đồng thời danh sách constraints."
                        )
                    if body_id is None and not has_point:
                        raise ValueError(f"Liên kết {index} cần một vật hợp lệ hoặc điểm neo tại đầu {side}.")
    if widget_key == "mafs-scene" and "points" in patch:
        point_ids = [pt["id"] for pt in merged.get("points", []) if isinstance(pt, dict) and pt.get("id")]
        if len(point_ids) != len(set(point_ids)):
            raise ValueError("Mỗi điểm trong cảnh hình học phải có ID riêng.")
    return merged
