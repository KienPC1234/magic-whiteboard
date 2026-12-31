"""Spatial layout and geometry tests for whiteboard.layout."""

from __future__ import annotations

from whiteboard.layout import (
    bboxes_overlap,
    element_bbox,
    elements_in_bbox,
    estimate_text_box,
    find_free_spot,
    is_arrow_path_clear,
    place_lesson_block,
)
from whiteboard.models import BBox, BoardElement, ElementStyle


def _make_el(
    el_id: str,
    el_type: str,
    x: float,
    y: float,
    width: float = 140.0,
    height: float = 60.0,
    *,
    points: list[list[float]] | None = None,
    hidden: bool = False,
) -> BoardElement:
    return BoardElement(
        id=el_id,
        pageId="page_1",
        sessionId="sess_1",
        type=el_type,  # type: ignore[arg-type]
        x=x,
        y=y,
        width=width,
        height=height,
        points=points,
        hidden=hidden,
        style=ElementStyle(strokeWidth=3.0),
    )


def test_empty_board_placement() -> None:
    pos_no_anchor = find_free_spot([], target_width=240.0, target_height=100.0)
    assert pos_no_anchor == (120.0, 120.0)

    anchor = BBox(x=200.0, y=150.0, width=180.0, height=80.0)
    pos_right = find_free_spot([], target_width=260.0, target_height=100.0, anchor=anchor)
    assert pos_right == (anchor.x + anchor.width + 56.0, anchor.y)


def test_lesson_column_stays_compact_while_clearing_a_student_block() -> None:
    heading = _make_el("heading", "text", 120, 120, 280, 60)
    student = _make_el("student", "text", 130, 215, 160, 50)
    side_note = _make_el("side-note", "text", 480, 130, 150, 45)
    distant = _make_el("other", "text", 1300, 2100)
    x, y = place_lesson_block([heading, student, side_note, distant], 540, 280, {"heading"}, {"heading"})
    assert (x, y) == (120, 293)
    assert not bboxes_overlap(BBox(x=x, y=y, width=540, height=280), element_bbox(student))


def test_lesson_pairs_a_graph_with_its_example_then_wraps() -> None:
    chart = _make_el("chart", "graph", 120, 120, 600, 320)
    example = _make_el("example", "text", 748, 120, 558, 490)
    assert place_lesson_block([chart], 558, 490, {"chart"}, {"chart"}) == (748, 120)
    ids = {"chart", "example"}
    assert place_lesson_block([chart, example], 558, 160, ids, ids) == (120, 638)
    assert place_lesson_block([chart, example], 558, 160, set(), ids) == (120, 662)


def test_crowded_board_avoids_overlapping_existing_elements() -> None:
    elements: list[BoardElement] = []
    for row in range(5):
        for col in range(5):
            elements.append(
                _make_el(
                    f"el_{row}_{col}",
                    "sticky" if (row + col) % 2 == 0 else "text",
                    x=100.0 + col * 220.0,
                    y=100.0 + row * 160.0,
                    width=160.0,
                    height=90.0,
                )
            )

    anchor = BBox(x=320.0, y=260.0, width=160.0, height=90.0)
    tw, th = 220.0, 100.0
    pad = 24.0
    px, py = find_free_spot(elements, tw, th, anchor=anchor, padding=pad)
    placed = BBox(x=px, y=py, width=tw, height=th)

    for el in elements:
        assert not bboxes_overlap(placed, element_bbox(el), padding=pad), (
            f"Placed box {placed} overlapped {el.id} ({element_bbox(el)})"
        )


def test_large_formula_estimation_and_collision_free_placement() -> None:
    long_latex = (
        r"\int_{-\infty}^{+\infty} e^{-x^2}\,dx = \sqrt{\pi}"
        r" \quad\Longrightarrow\quad \mathcal{F}\{f(t)\}(\omega)"
        r" = \int_{-\infty}^{\infty} f(t)e^{-i\omega t}\,dt"
    )
    est_w, est_h = estimate_text_box(long_latex, font_size=22.0, is_formula=True, max_width=700.0)
    assert 500.0 <= est_w <= 700.0
    assert est_h >= 44.0

    obstacles = [
        _make_el("f1", "formula", x=100.0, y=100.0, width=700.0, height=160.0),
        _make_el("f2", "formula", x=860.0, y=100.0, width=700.0, height=160.0),
    ]
    anchor = BBox(x=100.0, y=100.0, width=700.0, height=160.0)
    px, py = find_free_spot(obstacles, 700.0, 160.0, anchor=anchor, padding=30.0)
    placed = BBox(x=px, y=py, width=700.0, height=160.0)

    for obs in obstacles:
        assert not bboxes_overlap(placed, element_bbox(obs), padding=30.0)


def test_mixed_element_types_non_overlapping_placement() -> None:
    elements = [
        _make_el("s1", "stroke", 0.0, 0.0, points=[[120.0, 120.0], [240.0, 160.0], [280.0, 190.0]]),
        _make_el("h1", "highlight", 0.0, 0.0, points=[[120.0, 220.0], [320.0, 220.0]]),
        _make_el("a1", "arrow", 0.0, 0.0, points=[[290.0, 150.0], [420.0, 150.0]]),
        _make_el("t1", "text", 430.0, 120.0, width=180.0, height=60.0),
        _make_el("f1", "formula", 430.0, 210.0, width=260.0, height=90.0),
        _make_el("st1", "sticky", 720.0, 120.0, width=220.0, height=150.0),
        _make_el("sim1", "simulation", 120.0, 320.0, width=600.0, height=360.0),
        _make_el("pdf1", "pdf_page", 0.0, 0.0, width=1400.0, height=1800.0),
    ]
    anchor = element_bbox(elements[0])
    px, py = find_free_spot(elements, 260.0, 120.0, anchor=anchor, padding=20.0)
    placed = BBox(x=px, y=py, width=260.0, height=120.0)

    for el in elements:
        if el.type == "pdf_page":
            continue
        assert not bboxes_overlap(placed, element_bbox(el), padding=20.0), f"Overlapped {el.id}"


def test_pdf_page_ignored_as_obstacle() -> None:
    pdf_bg = _make_el("pdf_bg", "pdf_page", x=0.0, y=0.0, width=1200.0, height=1600.0)
    anchor = BBox(x=100.0, y=100.0, width=200.0, height=80.0)

    px, py = find_free_spot([pdf_bg], 240.0, 100.0, anchor=anchor, padding=24.0)
    assert (px, py) == (anchor.x + anchor.width + 56.0, anchor.y)

    # Confirm the annotation sits directly on top of the PDF page
    assert bboxes_overlap(BBox(x=px, y=py, width=240.0, height=100.0), element_bbox(pdf_bg), padding=0.0)


def test_pdf_annotation_reserves_a_readable_margin() -> None:
    document = _make_el("pdf", "pdf_page", x=60.0, y=40.0, width=1200.0, height=1600.0)
    annotation = _make_el("prior_note", "sticky", x=1316.0, y=100.0, width=390.0, height=130.0)
    selection = BBox(x=120.0, y=130.0, width=160.0, height=60.0)
    px, py = find_free_spot(
        [document, annotation], 390.0, 230.0, anchor=selection, protect_documents=True
    )
    proposed = BBox(x=px, y=py, width=390.0, height=230.0)
    assert not bboxes_overlap(proposed, element_bbox(document), padding=36.0)
    assert not bboxes_overlap(proposed, element_bbox(annotation), padding=36.0)


def test_is_arrow_path_clear_detects_obstacle_and_honors_ignore_ids() -> None:
    obstacle = _make_el("obs_1", "sticky", x=250.0, y=100.0, width=120.0, height=100.0)
    pdf_bg = _make_el("pdf_1", "pdf_page", x=0.0, y=0.0, width=1000.0, height=1000.0)
    other_arrow = _make_el("arr_1", "arrow", 0.0, 0.0, points=[[200.0, 50.0], [200.0, 250.0]])
    hidden_el = _make_el("hid_1", "text", x=250.0, y=100.0, width=120.0, height=100.0, hidden=True)

    existing = [pdf_bg, other_arrow, hidden_el, obstacle]

    assert not is_arrow_path_clear(100.0, 150.0, 500.0, 150.0, existing)
    assert is_arrow_path_clear(100.0, 150.0, 500.0, 150.0, existing, ignore_ids={"obs_1"})
    assert is_arrow_path_clear(100.0, 300.0, 500.0, 300.0, existing)


def test_elements_in_bbox_selects_strokes_and_formulas_within_margin() -> None:
    stroke_inside = _make_el("s_in", "stroke", 0.0, 0.0, points=[[102.0, 105.0], [180.0, 140.0]])
    stroke_margin = _make_el("s_margin", "stroke", 0.0, 0.0, points=[[206.0, 120.0], [260.0, 120.0]])
    formula_inside = _make_el("f_in", "formula", x=110.0, y=160.0, width=80.0, height=30.0)
    formula_far = _make_el("f_far", "formula", x=400.0, y=400.0, width=80.0, height=30.0)
    hidden_inside = _make_el("h_in", "formula", x=110.0, y=110.0, width=60.0, height=30.0, hidden=True)

    box = BBox(x=100.0, y=100.0, width=100.0, height=100.0)
    matched = elements_in_bbox(
        [stroke_inside, stroke_margin, formula_inside, formula_far, hidden_inside],
        box,
        margin=8.0,
    )
    matched_ids = {el.id for el in matched}
    assert matched_ids == {"s_in", "s_margin", "f_in"}
