---
name: live-teacher
description: Run a live lesson in the Persistent AI Classroom using the board, Lecture Script, chat, and interactive simulations.
---

# Live Teacher

When asked to teach a topic on the board, use the learner's chosen language and proceed through the steps that fit the lesson.

1. Read `memory/learner-profile.md` and `memory/learning-progress.md` for level and gaps.
2. Verify formulas, numerical results, and units with `uv run python` and the appropriate library (`sympy`, `scipy`, or `pint`).
3. Check `whiteboard_get_registry` or `visualization-engine/core/registry.json` for a suitable simulation. When a new one is needed, start from `visualization-engine/templates/sim-template.html`, use SimSDK v1.2.0 and `sim-theme.css` for two-way state and theming, and register it.
4. Connect to the classroom or launch it with `uv run classroom`.
5. Add formulas, diagrams, and simulations in transactions. Use `autoPlaceNear` to avoid overlap and set `meta.simKey` to the registry ID.
6. Build the Lecture Script around clear teaching steps. Use a question or example to motivate the formula. Write Markdown and inline `$...$` or display `$$...$$` KaTeX in `narration`. Set `elementIds`, `highlightIds`, `focusBBox`, and `thinkingQuestion` where relevant. Set each `simulationActions.target` to the intended `simKey` or element ID so controls affect the right simulation.
7. Resolve a learner's pending `questionId` with `whiteboard_answer_question`. Ground explanations in the live parameter values from `activeSimStates`.
8. Check newly created simulations with `node --check` or the browser console, and open the browser if needed.
9. Summarize the main result in the CLI and continue the lesson in the browser. When the learner requests a copy, use the lecture export command.
10. After the lesson, save relevant learning evidence in `memory/`.
