# Whiteboard Agent Guide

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

Use raw LaTeX in `add_formula` and `$...$` / `$$...$$` in Markdown text. Place annotations beside student work without overlapping existing elements. Group related MCP edits inside one batch so they can be undone atomically.

## Low-Step Simulations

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
