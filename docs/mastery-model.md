# Mastery Model, Learning Evidence, and Assessment

`whiteboard/learning/` (`evidence.py` and `mastery.py`) is the single authoritative service (`MasteryService`) for exercise attempts, assistance tracking, skill-level mastery, misconception lifecycles, and spaced-review scheduling.

## Evidence Classification

| Evidence Type | Source | Mastery Effect |
| --- | --- | --- |
| `exposure` | Viewing a lecture or live presentation | Caps at Level 1 (Introduced). Never grants independent mastery. |
| `assisted_practice` | Correct answer after viewing hints, AI help, or solution | Caps at Level 2 (Supported performance). |
| `independent_correct` | Verified correct answer with `assistance_status = independent` | Eligible for Level 3 (Independent performance on familiar problems). |
| `transfer` | Independent correct answer on a `transfer` / `new_representation` variant | Eligible for Level 4. |
| `delayed_independent` | Independent correct answer in `delayed_retrieval` context | Eligible for Level 5 (with transfer and repeated independent evidence). |
| `self_reported_review` | Clicking `"Đã nhớ"` (`verifiedRecall = false`) | Updates review interval only; never promotes mastery. |

These 0–5 levels are **product heuristics**, not universally validated psychometric measurements.

## Persistent Attempts and Assistance

- Every submission appends a new row to `exercise_attempts` instead of overwriting prior attempts.
- `client_submission_id` enforces idempotency on duplicate network retries.
- `exercise_assistance_events` automatically logs predefined hints, AI hints, partial/full solutions, and board corrections (`POST /api/learning/exercises/{id}/assistance`).

## Idempotent Session Wrapup

`MasteryService.wrapup_session`:
- Filters exercises strictly to the wrapped-up `subject` and `topic` (preventing cross-topic contamination).
- Writes a deterministic `evidence_key` to `learning_evidence_log` so repeated wrapups without new evidence are idempotent and never inflate mastery.
- Preserves established spaced-review intervals (`interval_days > 1`) when there are no new incorrect exercises.

## Skill-Scoped Misconceptions and Reasoning Analysis

- Misconceptions track `skill_id`, `error_category`, and lifecycle (`observed`, `needs_review`, `confirmed`, `improving`, `resolved`).
- Only an **independent** correct attempt on a matching `skill_id` can advance a misconception to `improving` or `resolved`.
- `analyze_student_method` evaluates `student_method` deterministically without claiming knowledge of reasoning when no method was provided.
