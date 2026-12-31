from io import BytesIO

import pytest
from PIL import Image

from whiteboard.figure_renderer import render_python_figure


@pytest.mark.parametrize("kind", ["heatmap", "contour", "surface"])
def test_renders_scientific_png(kind: str) -> None:
    png, width, height = render_python_figure({
        "kind": kind, "title": "Phân bố nhiệt", "valueLabel": "°C",
        "x": [-1, 2, 4], "y": [0, 3], "values": [[1, 2, 5], [4, 8, 10]],
    })
    with Image.open(BytesIO(png)) as image:
        assert image.format == "PNG"
        assert image.size == (width, height) == (1152, 768)
        assert image.convert("RGB").getcolors(8) is None


@pytest.mark.parametrize("values", [[[1, 2], [3]], [[1, 2], [3, float("inf")]]])
def test_rejects_invalid_grids(values: list[list[float]]) -> None:
    with pytest.raises(ValueError):
        render_python_figure({"kind": "heatmap", "title": "Lưới", "values": values})
