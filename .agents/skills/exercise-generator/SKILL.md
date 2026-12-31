---
name: exercise-generator
description: Create practice problems at the learner's level, with progressive hints and verified answers.
---

# Exercise Generator

Use when the learner asks for practice or agrees to try a concept from the current lesson.

1. Check `memory/learning-progress.md`, `memory/knowledge-gaps.md`, and `memory/mistakes.md` for current ability and recurring errors.
2. Pick a level based on the goal:
   - **Recall:** identify notation, read a graph, or apply a definition directly.
   - **Understanding:** compare cases, change a parameter, or infer inputs from a result.
   - **Application:** solve a concrete problem or combine the topic with an earlier skill.
   - **Analysis:** find an error, test a boundary case, or prove a small consequence.
3. Verify calculation answers and units with `uv run python` using SymPy, NumPy, or Pint as appropriate. State rounding or tolerance when relevant.
4. Give the problem first. If the learner asks for help, start with a strategy hint and then offer a formula or intermediate step. Reveal the answer on request.
5. Write longer sets to `exercises/<subject>-<topic>.md` with Unicode math, or use HTML for complex notation.

## Example progression

- For f(x) = x³ − 3x, find f′(x) and the points where the tangent is horizontal.
- Explain why x = 1 is a local minimum and x = −1 is a local maximum without plotting the whole graph.
- Check the claim that x = 0 is a local extremum of f(x) = x³ because f′(0) = 0.

## References

- Feedback: `.agents/skills/learning-assessment/SKILL.md`
- Verification: `.agents/skills/math-solver/SKILL.md`
- Exercise files: `exercises/`
