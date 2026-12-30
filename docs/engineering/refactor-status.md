# Magic Whiteboard Refactor Status

Updated: 2026-12-30

## Shared Contracts

### Agent Execution States (`whiteboard/agent/state.py`)
`IDLE`, `PLANNING`, `THINKING`, `STREAMING`, `EXECUTING_TOOL`, `WAITING_FOR_RENDER`, `WAITING_FOR_STUDENT`, `EVALUATING_RESPONSE`, `PAUSED`, `CANCELLING`, `CANCELLED`, `COMPLETED`, `ERROR`

Legal transitions enforced by `ALLOWED_TRANSITIONS` and `AgentStateMachine`.
Stale `requestId` / `runId` transitions cannot overwrite newer states or an active `WAITING_FOR_STUDENT` state.

### Pending Prompt Persistence (`pending_prompts` table)
Columns: `id`, `session_id`, `page_id`, `request_id`, `run_id`, `question`, `hint`, `focus_element_ids_json`, `status`, `student_response`, `context_json`, `created_at`, `updated_at`.
Resolution uses atomic conditional `UPDATE ... WHERE id = ? AND status = 'waiting'` for guaranteed single resume.

### Render Acknowledgement Payload (`element_ack`)
Correlation fields: `eventId`, `elementId`, `revision`, `sessionId`, `pageId`, `clientId`, `status` (`received` | `mounted` | `rendered` | `visible` | `failed`), `error`.
`useBoardSocket` emits `received` on WS arrival; `App.tsx` emits `rendered` after React commit + `requestAnimationFrame`.

## Issue Matrix

| ID | Description | Severity | Owner | Dependencies | Repro Status | Impl Status | Tests |
|----|-------------|----------|-------|--------------|--------------|-------------|-------|
| P0-1 | `ask_student` does not deterministically pause agent loop | P0 | Agent A + E | Agent C (`pending_prompts`) | Confirmed | Done | `test_agent_pause_resume.py` (6 passed) |
| P0-2 | Undo/Redo fails to invalidate stale redo branch | P0 | Agent C | None | Confirmed | Done | `test_db_transactions.py` (12 passed) |
| P0-3 | Selective undo overwrites subsequent edits without conflict check | P0 | Agent C | None | Confirmed | Done | `test_db_transactions.py` (12 passed) |
| P0-4 | `/api/batch` uses separate DB connections/commits per action | P0 | Agent C + D | Agent C (`apply_batch_atomic`) | Confirmed | Done | `test_realtime_and_batch.py` (11 passed) |
| P1-1 | Duplicate `ask_student` declaration in `TOOL_SCHEMAS` | P1 | Agent B | None | Confirmed | Done | `test_tool_registry.py` (13 passed) |
| P1-2 | `completed_calls` deduplicates mutable writes (`x=100 -> 500 -> 100`) | P1 | Agent B + A | Agent B (`registry.py`) | Confirmed | Done | `test_tool_registry.py` + `test_agent_pause_resume.py` |
| P1-3 | `useBoardSocket` sends `element_ack: rendered` before React handles event | P1 | Agent D + E | None | Confirmed | Done | `test_realtime_and_batch.py` + TS check |
| P1-4 | Math verifier lacks typed verdicts and safe expression handling | P1 | Agent F | None | Confirmed | Done | `test_math_verifier.py` (25 passed) |
| P1-5 | `test_ws_and_flows` fails due to missing async pytest mark / live server script | P1 | Baseline | Live server | Confirmed | Documented | Standalone script |
| P1-6 | Frontend lacks interactive `student_prompt` UI and refresh recovery | P1 | Agent E | Agent A + D | Confirmed | Done | Zero TS errors in owned files |
| P1-7 | WS/HTTP revision-aware reconciliation and stale event protection | P1 | Agent D + E | Agent C | Confirmed | Done | `test_realtime_and_batch.py` + TS check |
| P2-1 | Modularize agent state & tool registry | P2 | Agent A + B | None | Confirmed | Done | Unit tests passing |
| P2-2 | Verify board spatial layout & collision avoidance | P2 | Pending | None | Not repro | Deferred | Existing E2E tests |

## Preserved Uncommitted User Files (Untouched)
- `web/src/components/LLMSettingsModal.tsx`
- `web/src/components/Modals.tsx`
- `web/src/components/QuickPlotModal.tsx`
- `web/src/components/ReplayBar.tsx`
- `web/src/components/TopBar.tsx`
- `web/src/components/ui/`

Note: `npm run typecheck` reports pre-existing TS errors exclusively in those preserved uncommitted files (`Select` / `TextareaProps` refactor in progress by user). All files edited/created by this mission have 0 TypeScript errors.
