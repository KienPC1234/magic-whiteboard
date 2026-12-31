---
name: learning-assessment
description: Assess a learner's understanding, verify submitted work, diagnose errors, and record evidence of mastery.
---

# Learning Assessment

Assess on request or when a major topic needs evidence before assigning mastery of 4/5 or higher.

1. Choose a format based on the goal:
   - **Diagnostic:** 3–5 questions from prerequisites to advanced applications.
   - **Formative:** 1–3 short questions during the lesson.
   - **Summative:** cover the relevant skills with at least one synthesis question and one boundary case.
2. Present one question or a group of at most three. Withhold hints during assessment until requested and record which answers used help.
3. Verify calculation results with `uv run python`. Use the learner's submitted steps to distinguish conceptual errors, missing assumptions or units, and calculation errors. Cite the relevant step and explain why it fails. Use a counterexample when useful.
4. Assign a level from 0 to 5 based on observed work and update the appropriate progress, gap, mistake, or review record under `memory/`. An unclear or prompted answer is insufficient evidence of independent mastery.
5. End feedback with one or two specific next actions based on the learner's work.

## References

- Guided assessment: `.agents/skills/socratic-tutor/SKILL.md`
- Progress records: `.agents/skills/learning-memory/SKILL.md`
- Spaced review: `.agents/skills/knowledge-review/SKILL.md`
