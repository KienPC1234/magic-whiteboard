# Live Teaching Director and Presentation Timeline

Magic Whiteboard V4 adds an autonomous presentation layer (`whiteboard/teaching/` and `web/src/features/presentation/`) integrated with the existing agent runtime, Lecture Script, SQLite database, and WebSocket hub.

## Architecture

```mermaid
flowchart LR
    Agent[Agent Runtime + Lecture Tools] -->|add_lecture_step / link_lecture_elements| Director[TeachingDirector]
    Director -->|SQLite teaching_timelines| DB[(SQLite WAL)]
    Director -->|WS teaching_timeline_updated| UI[useTeachingTimeline]
    UI -->|Adaptive client clock| Controls[PresentationControls + TeachingCaption]
    UI -->|Progressive reveal| Canvas[WhiteboardCanvas]
    Student[Student Chat Interruption] -->|POST /api/classroom/chat| Director
    Director -->|Direct playback command| Controls
    Director -->|Clarification + visible segment context| Agent
```

## Presentation Lifecycle

1. **Sync**: When the AI saves lecture steps (`add_lecture_step`, `link_lecture_elements`) or via `POST /api/teaching/sync`, `TeachingDirector` builds a validated `TeachingTimeline` with typed `TimelineActionType` actions (`reveal_element`, `wait_for_render`, `focus_element`, `highlight_element`, `observe_simulation`, `explain`, `ask_optional_question`).
2. **Progressive visibility**: `revealedElementIds` and `futureElementIds` are derived from `currentSegmentIndex` without mutating persisted board data. Undo/redo, replay, screenshots, and exports remain untouched.
3. **Adaptive pacing**: `compute_segment_duration_ms` estimates reading and observation time from word count, math token density, formula/simulation presence, reflection pause, and `playbackSpeed` (`0.5x`–`2.0x`).
4. **Optional speech**: Client-side Web Speech API (`vi-VN`) is opt-in via the speaker button, cancels immediately on pause or interruption, and falls back to captions automatically.
5. **Camera respect**: `App.tsx` focuses segment elements only when `followTeacher` is active; manual panning/zooming disables follow until the learner clicks **Theo bảng**.

## Natural Interruption Handling

Incoming messages on `POST /api/classroom/chat` pass through `TeachingDirector.handle_student_message`:

| Category | Examples | Behavior |
| --- | --- | --- |
| Direct playback | `"Khoan."`, `"Dừng lại để mình đọc."`, `"Tiếp tục đi."`, `"Nói chậm lại."`, `"Bỏ qua phần này."` | Handled directly in backend with zero LLM calls; updates timeline state and persists checkpoint. |
| Clarification | `"Khoan, tại sao h lại tiến về 0?"` | Pauses presentation (`status = interrupted`), saves exact `segmentIndex`, injects `[LIVE PRESENTATION INTERRUPTION]` with visible elements into the AI turn. |
| Adaptive re-explanation | `"Giải thích đoạn vừa rồi theo cách dễ hơn."` | Same as clarification plus `adaptiveReexplain = true`, instructing the AI to switch representation rather than repeat wording. |

## Persistence and Restart

Timelines and checkpoints persist in `teaching_timelines`. On page load or application restart, `GET /api/teaching/state` restores the exact segment index and status while `validate_timeline_targets` removes references to deleted board elements.

## Known Limitations

- Speech synthesis relies on browser Web Speech API voices when enabled; offline Vietnamese voice availability varies by OS.
- Client-side progressive element reveal applies to elements linked to lecture steps; unlinked freehand elements remain visible.
