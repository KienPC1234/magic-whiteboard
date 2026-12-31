# Whiteboard Agent Guide

Agent instructions and project skills are written in English. **Cài đặt AI → Ngôn ngữ trả lời** controls the language of new tutor replies and generated lessons. The tutor applies the [MagicBoard antislop skill](../.agents/skills/antislop/SKILL.md) when composing an answer. The [upstream Stop Slop skill](../.agents/skills/stop-slop/UPSTREAM.md) is available for reference.

Use `read_skill` with a skill name first. Its `resources` lists Markdown files available inside that skill. Pass a listed relative path to load just that reference, or pass `nextOffset` as `offset` to continue reading a long file.

The provider request starts with a stable tutor prompt for the chosen language. Turn instructions, messages and board context follow it. The classroom status reports `cachedInputTokens` and `uncachedInputTokens` when the API supplies cache usage. Missing fields mean the provider did not report a measurement.

## Default Loop

1. Use the `sessionId` and `pageId` provided in the current chat turn. Prefer formulas, text, selection boxes, lecture steps, document summaries, and simulation parameters already present in context.
2. Answer simple conceptual questions directly. When the learner asks to write on the board, use `annotate_selection` or the targeted board mutation tool. Call `get_board_state`, `get_selection`, or `inspect_board_visual` only when required data is missing.
3. For calculations, call `verify_math_python` once with the exact expression, assumptions, and values to verify. Keep the verified output concise for the next step.
4. When a lesson includes uploaded textbook PDFs, use `list_documents` and `search_documents(query)` to retrieve exact passages instead of guessing.
5. After editing the board, state clearly where the learner should look or what parameter to adjust next. When a pause for student input is appropriate, call `ask_student` so the agent enters `WAITING_FOR_STUDENT` and waits for a reply or board update before continuing.
6. When MCP or CLI handles a queued question, resolve it via `whiteboard_answer_question`.

In the app, select an object or use the **Question Pen (Q)** to circle a region, then choose **Explain**, **Hint**, **Find Error**, or type a prompt inline. Each turn carries the active page, selected element IDs, and selection bounding box. Call `inspect_board_visual` only when reading images, PDF pages, or handwritten strokes.

| Task | In-App Agent | MCP / CLI |
| --- | --- | --- |
| Explain a circled region | `annotate_selection` near the selection | `whiteboard_get_selection`, then `whiteboard_apply_batch` |
| Update Lecture Script | `get_lecture_state` if unknown, then `add_lecture_step` or `add_lecture_explanation` | `lecture_*` tools |
| Read textbook PDFs | `list_documents`, `search_documents` | `GET /api/documents/search` |
| Insert a simulation | `add_simulation` with a known preset (`get_simulation_catalog` when discovering) | `whiteboard_get_registry`, then `whiteboard_add_simulation` or batch |
| Update an active simulation | `set_simulation_params` with the target element ID and params | Attach `simulationActions` buttons to lecture steps |
| Inspect handwriting or images | `inspect_board_visual` scoped to the target region | `whiteboard_get_screenshot` scoped to the region |
| Pause for the student | `ask_student(question, hint, focusElementIds)` | Post a question or wait for the next turn |
| Quản lý trang | `list_pages`, `create_page`, `update_page`, `request_page_deletion` | Người dùng xác nhận xóa trong menu trang |

Use raw LaTeX in `add_formula` and `$...$` / `$$...$$` in Markdown text. Place annotations beside student work without overlapping existing elements. Group related MCP edits inside one batch so they can be undone atomically.

## Low-Step Simulations

For an editable decision or split, call `add_flowchart` with `nodes: [{key, label}]` and `edges: [{from, to, label}]`. The edge label is optional. The board places nodes by dependency and keeps the connectors attached when they move. Use Mermaid for loops and larger diagrams. The **Sắp xếp lại bảng** button packs AI-authored blocks in reading order on the current page and keeps connected diagrams together.

Prefer the **foundation primitives** documented in [board-widgets.md](board-widgets.md) before creating or picking niche presets: `step-sequence` (step-by-step walkthrough), `data-table` (table/comparison/matrix), `recall-card` (flashcard/quiz), `formula-explorer` (general parameter sliders), `add_mermaid_diagram` (`flowchart`, `graph`, `sequenceDiagram`, `stateDiagram-v2`, `classDiagram`, `erDiagram`, `mindmap`), and pick the **right visualization library** instead of overusing `add_plot` (Recharts):

| Need | Tool / `simKey` | Why |
| --- | --- | --- |
| Discrete data, bar charts, time series, comparisons | `add_plot` (Recharts) | Best for tabular/statistical series |
| Cartesian geometry, vectors, draggable points, continuous curves | `add_simulation("mafs-scene")` | Pure React declarative math + `MovablePoint` |
| Accurate functions with asymptotes (`1/x`, `tan`), implicit/parametric curves, live tangents, deep zoom | `add_simulation("function-plot")` | D3 math plotter, handles discontinuities automatically |
| 3D surfaces, 3D scatter, contours, heatmaps, heavy scientific data | `add_simulation("plotly-chart")` | WebGL 2D/3D interactive scientific rendering |

Start from what the learner needs to observe: pick one working preset, one primary parameter, and one meaningful comparison. Use `add_simulation` with JSON parameters rather than generating full HTML/JS from scratch.

- **Matter.js** for 2D mechanics: `matter-physics-pendulum`, `matter-physics-projectile`, `matter-physics-collision`.
- **Mafs** for functions, vectors, oscillations, and waves: `mafs-function-transform` plots `y = a*f(x - h) + k` alongside the reference curve.
- Dedicated quantitative presets when measurement matters: `projectile-motion`, `simple-pendulum`, `derivative-tangent`, `riemann-sum`.
- When a phenomenon cannot be represented by an existing preset, use [SimSDK](../visualization-engine/templates/sim-template.html) and the [Visualization Engine guide](../visualization-engine/README.md).

Example app tool call for reflecting and shifting a parabola:

```json
{
  "simKey": "mafs-function-transform",
  "title": "Reflection and shift of a parabola",
  "params": {"family": "quadratic", "a": -1, "h": 2, "k": 1}
}
```

A button inside `add_lecture_step.simulationActions` can target the inserted instance by ID:

```json
{"label": "Compare with h = 0", "target": "<elementId>", "params": {"h": 0}}
```

For new custom simulations, verify in the board and directly in a browser: check mouse/keyboard controls, units, initial state, dark mode, and narrow iframe widths. Sync controls through `SimSDK.bindBridge`, `controls.sync()`, and `emitState(snapshot())` on user interaction. Send only compact parameters relevant to tutoring questions.

## WebSocket Render Acknowledgment

When the backend broadcasts `element_added` or `element_updated`, the browser automatically sends back:

```json
{"type": "element_ack", "elementId": "<id>", "status": "rendered"}
```

The server records recent acknowledgments in `ConnectionHub.element_acks` so the runtime can verify frontend delivery.

## Cost Control and Loop Limits

When using an OpenAI-compatible provider, the **Adaptive tools** option in AI Settings sends only the tool groups matching the user intent, plus `load_tools` to unlock additional groups on demand. Turn it off if a model frequently omits needed groups.

Conversation history sent to the model prioritizes the most recent completed user/assistant pairs within a character budget, while the full transcript remains stored in SQLite. When vision is enabled, region screenshots are created temporarily and attached only on turns that inspect visual content.

Each turn enforces step and tool execution limits. Successful read-only calls are cached within the turn and invalidated when the board mutates. All agent mutations remain undoable via **Undo AI action**.
## Web Research

For the OpenAI-compatible tutor, set `SEARXNG_URL=http://127.0.0.1:8080` in MagicBoard's `.env` or server environment and restart. Use the base URL of your own SearXNG instance, and enable `json` under `search.formats` on that instance. For example, ask “Tra cứu nguồn chính thức về tiêu chí IELTS Writing Task 1 và đưa link.”

`search_web` sends the search query to the configured instance. `fetch_web` reads public HTML and plain text directly, with a bounded response and redirect policy. It works without a SearXNG instance when a public link is already available. For PDFs, use the existing board document import. The reader does not run page JavaScript or use a logged-in browser session.
