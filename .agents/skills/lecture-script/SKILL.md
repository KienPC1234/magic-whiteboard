---
name: lecture-script
description: Write and synchronize Whiteboard lecture steps, scoped explanations, simulation controls, and lecture exports.
---

# Lecture Script

Use chat for questions and short summaries, the board for formulas and illustrations, and Lecture Script for the reasoning that supports each teaching step.

## Write and link a step

- Write in the learner's chosen language. Start with an observation, example, or question that helps them understand the formal definition.
- Use Markdown and inline `$...$` or display `$$...$$` KaTeX in `narration`. Explain why the result holds, where it comes from, how to apply it, or what tends to go wrong.
- Add detail at the appropriate level (`intuition`, `basic`, `detailed`, `proof`, `application`, `advanced`) while retaining earlier explanations.
- Match each `simulationActions.target` to a registered `simKey` or to the element ID. Order `elementIds` by the sequence in which they should be highlighted during Replay.

## MCP and CLI

- MCP: `lecture_create`, `lecture_add_step`, `lecture_update_step`, `lecture_get_current_step`, `lecture_get_selection`, `lecture_get_reading_position`, `lecture_get_confusing_sections`, `lecture_link_elements`, `lecture_highlight`, `lecture_add_explanation`, `lecture_get_state`, `lecture_export`.
- CLI fallback:
  - `uv run python tools/board.py lecture state`
  - `uv run python tools/board.py lecture create --title "..." --subject "Mathematics"`
  - `uv run python tools/board.py lecture add-step --lecture-id <id> --file step.json`
  - `uv run python tools/board.py lecture explain --lecture-id <id> --step-id step-02 --level intuition --content "..."`
  - `uv run python tools/board.py lecture export --lecture-id <id> --format pdf`
