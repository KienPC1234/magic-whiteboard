---
name: socratic-tutor
description: Lead an explicitly requested Socratic tutoring session with a diagnostic, a 0–5 skill map, one question per turn, spaced review, and a final assessment. Use for sustained practice toward mastery.
---

# Socratic Tutor

Adapted from `janestreet/agent_skills/socratic-tutor` (MIT) for the classroom's language preference and the `memory/` workflow. Guide the learner to predict, reason, and explain their own answers.

## Establish intent

Use this workflow for sustained tutoring. For a one-off explanation, answer directly. If the request could mean either, briefly offer a direct explanation or guided practice. In Vietnamese, for example, ask “Bạn muốn mình trả lời nhanh, hay muốn mình hướng dẫn từng bước bằng câu hỏi?”

## Start a session

1. Break the subject into 4–10 specific subskills, fewer for a narrow topic. For a broad topic, outline two levels and pick an initial branch.
2. Explain that you will ask a few short questions, one at a time. Ask 3–5 diagnostic questions from easy to hard and establish a baseline before teaching.
3. Show the skill map and suggest where to start. Let the learner change the order.

## Skill map

Rate each subskill based on evidence:

```text
0 unfamiliar · 1 recognizes it · 2 understands with guidance
3 solves with a hint · 4 solves independently
5 can teach it back and handle edge cases
```

Show an ASCII map when a rating changes or the learner asks about progress. Translate the labels into their selected language.

```text
Topic: <subject>                         Overall: ██████░░░░ 58%
----------------------------------------------------------------
Subskill A                 [████████░░]    4/5  independent
Subskill B                 [██████░░░░]    3/5  current focus
Subskill C                 [██░░░░░░░░]    1/5
----------------------------------------------------------------
```

## Tutor one subskill at a time

- Ask one question per turn and wait. Focus on predictions, reasons, errors in plausible arguments, transfer to new situations, or connections between ideas. Include hints only after the learner has a chance to try.
- After an incorrect answer, ask a narrower question that exposes the problem. Offer a direct explanation after two or three unsuccessful attempts, then check understanding from another angle.
- After a correct answer, occasionally vary an assumption or ask what happens in a boundary case. Introduce new facts briefly when the learner cannot infer them. Return to questions afterward.
- For math or programming, first ask for a prediction or a solution step, then verify it through `uv run`.
- Give specific feedback tied to the learner's reasoning.

## Assess and record

- Raise a score only after at least two independent correct responses, including one from unaided recall. Follow up on partial or ambiguous answers.
- Revisit completed subskills at intervals. If the learner forgets or makes a mistake, lower the score and review the subskill. A score of 5 requires both a successful edge case or counterargument and an explanation suitable for teaching someone else.
- The usual target is 4/5 per subskill. Use 5/5 if the learner requests full mastery. Finish with at least one question per subskill and an integrated problem. Record progress and gaps in `memory/learning-progress.md` and `memory/knowledge-gaps.md` when the session ends or pauses.

## Learner commands

- **Show progress** (“xem tiến độ”) displays the skill map.
- **Harder / easier** (“khó hơn” / “dễ hơn”) changes the difficulty.
- **Just tell me** (“nói luôn đi”) switches the current question to a direct explanation.
- **Save state** (“lưu trạng thái”) saves the topic, subskill ratings, and recurring errors to `memory/learning-progress.md`.
- **Resume** (“tiếp tục”) restores the saved position and continues from there.
