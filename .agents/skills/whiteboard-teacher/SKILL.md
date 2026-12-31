---
name: whiteboard-teacher
description: Teach or review work directly on the AI Whiteboard. Add KaTeX explanations by the learner's selection, connect steps, mark errors or relevant rules, and resolve queued questions.
---

# Whiteboard Teacher

1. Read the current selection, pending questions, and board state. With the CLI, use `selection`, `questions --status pending`, and `inspect` through `uv run python tools/board.py`. When `activeSimStates` is present, use the actual parameters the learner is looking at.
2. For ambiguous handwriting, call `whiteboard_get_screenshot` with `region_json` to crop to the relevant area. Ask the learner to confirm if you still cannot read it reliably.
3. Verify nontrivial calculations with the appropriate Python library, such as SymPy, NumPy, or Pint, through `uv run python`.
4. Write the solution using a batch transaction. Use `autoPlaceNear` to place it beside the selected work. Add an `arrow` from the original expression to the transformation and a `highlight` where the relevant change occurs.
5. Resolve the question through `whiteboard_answer_question` or the `answer_question` batch operation when the request includes a `questionId`.
6. If reporting back in a terminal, summarize the board edits briefly and use Unicode notation for formulas.
