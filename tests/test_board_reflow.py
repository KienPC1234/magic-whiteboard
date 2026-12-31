from whiteboard.board_reflow import plan_board_reflow
from whiteboard.layout import build_branch_flowchart
from whiteboard.models import BoardElement, LectureStep


def test_reflow_wraps_related_blocks_and_preserves_a_connected_diagram():
    def block(eid, kind, x, y, **kwargs):
        return BoardElement(id=eid, sessionId="s", pageId="p", type=kind, x=x, y=y,
                            width=480, height=150, **kwargs)

    student = block("student", "text", 100, 100)
    chart = block("chart", "graph", 3000, 3000, author="agent")
    example = block("example", "text", 4200, 4700, author="agent")
    left = block("left", "shape", 1400, 7000, author="agent")
    right = block("right", "shape", 1940, 7000, author="agent")
    arrow = block("edge", "arrow", 0, 0, author="agent", points=[[1880, 7075], [1940, 7075]],
                  relatedElementIds=["left", "right"])
    mixed = block("mixed", "arrow", 0, 0, author="agent", points=[[200, 240], [200, 460]],
                  relatedElementIds=["student", "locked"])
    locked = block("locked", "shape", 100, 460, author="agent", locked=True)
    original = [student, chart, example, left, right, arrow, mixed, locked]
    step = LectureStep(lectureId="lesson", stepId="one", indexOrder=0, title="Example", narration="Read the chart.",
                       elementIds=["chart", "example"])
    moves, focus = plan_board_reflow(original, [step], 1220, {"example": (1, 95)}, "one")
    patches = {move["id"]: move["patch"] for move in moves}
    assert set(patches) == {"chart", "example", "left", "right", "edge"}
    assert patches["example"]["height"] == 95
    assert patches["chart"]["y"] == patches["example"]["y"] >= 278
    assert patches["right"]["x"] - patches["left"]["x"] == 540
    assert patches["edge"]["points"][0][0] == patches["left"]["x"] + 480
    assert focus is not None and focus.width == 988
    arranged = [el.model_copy(update=patches.get(el.id, {})) for el in original]
    assert plan_board_reflow(arranged, [step], 1220, {"example": (1, 95)}, "one")[0] == []


def test_branch_flowchart_has_labeled_connections_and_aligned_branches():
    nodes = [{"key": key, "label": key.capitalize()} for key in ("start", "yes", "no", "end")]
    edges = [
        {"from": "start", "to": "yes", "label": "Có"},
        {"from": "start", "to": "no", "label": "Không"},
        {"from": "yes", "to": "end"},
        {"from": "no", "to": "end"},
    ]
    result = build_branch_flowchart(nodes, edges, [], "p")
    root, yes, no, end = result[:4]
    assert root.meta["decision"] and root.x < yes.x == no.x < end.x
    assert yes.y < root.y < no.y
    assert result[4].relatedElementIds == [root.id, yes.id]
    assert result[4].content == "Có"
