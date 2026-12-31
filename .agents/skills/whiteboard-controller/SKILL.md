---
name: whiteboard-controller
description: Operate the AI Whiteboard through MCP or tools/board.py. Read board state, selections, queued questions, and simulations. Apply board edits, undo AI actions, or export PDF.
---

# Whiteboard Controller

The classroom runs at `http://127.0.0.1:8765`. Use context already supplied by the app. Consult the [whiteboard agent guide](../../../docs/whiteboard-agent.md) for when to use the app, MCP, or CLI.

## Read the board

Prefer connected `whiteboard_*` MCP tools. Use the equivalent CLI command through `uv run` when MCP is unavailable.

| Task | MCP | CLI |
| --- | --- | --- |
| Read page state | `whiteboard_get_state` | `uv run python tools/board.py inspect` |
| Read a selection and its `freeSpotRight` | `whiteboard_get_selection` | `uv run python tools/board.py selection` |
| Read pending Ask AI questions | `whiteboard_get_pending_questions` | `uv run python tools/board.py questions --status pending` |
| Read the registry and `templateUrl` | `whiteboard_get_registry` | Registry at `visualization-engine/core/registry.json` |
| Read recent edits | `whiteboard_get_recent_changes` | `uv run python tools/board.py changes --limit 30` |
| Capture the board or a region using `region_json` | `whiteboard_get_screenshot` | `uv run python tools/board.py screenshot` |

Manage the server with `uv run python tools/board.py start --open`, `uv run python tools/board.py status`, or `uv run python tools/board.py stop`. Use current parameters from `activeSimStates` to explain a running widget or iframe.

## Edit within the learner's request

- Group related operations with `whiteboard_apply_batch` or `uv run python tools/board.py apply --file outputs/actions.json` so one undo can revert the group.
- For text and formulas, `whiteboard_add_text` and `whiteboard_add_formula` accept `width`, `height`, and `auto_place_near_bbox_json` from `selectionBox`. The backend estimates wrapped height within `max_width=560` to limit overlap.
- For standalone operations, use `whiteboard_update_element(element_id, patch_json)`, `whiteboard_delete_element(element_id)`, or `whiteboard_clear_page(session_id, page_id)`. Clear-page skips elements with `locked: true`. Preserve learner work unless they explicitly ask to remove it. Annotate beside the work when reviewing it.
- Close a queued question with `whiteboard_answer_question(question_id, response)` or the `answer_question` batch operation after answering it.
- Undo the latest AI group with `whiteboard_undo_agent_action` or `uv run python tools/board.py undo-agent`. Export PDF with `whiteboard_export_pdf` or `uv run python tools/board.py export --pdf`.

Use black or white for primary content, blue (`#2563eb`) for teacher notes, green (`#16a34a`) for correct results, red (`#dc2626`) for mistakes, orange (`#ea580c`) for active selections, and purple (`#7c3aed`) for key formulas.
