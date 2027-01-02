# Classroom agent runtime

The OpenAI-compatible runtime coordinates one active request per session. The legacy CLI provider keeps its existing bridge. Both use the same SQLite classroom and event contracts.

```mermaid
flowchart LR
    Q[Session queue] --> C[Intent and bounded context]
    C --> P[Verifiable deliverables]
    P --> L[Provider turn]
    L --> T[Tool registry and executor]
    T --> D[SQLite commit]
    D --> R[WebSocket delivery and renderer ACK]
    T --> V[Record tool evidence]
    R --> V
    V -->|Work remaining and budget available| L
    V -->|Pause| S[Pending prompt and teaching checkpoint]
    S -->|Student reply and continuation committed together| Q
    V --> F[Completed or partial chat message]
    L -->|Stream error or cancellation| E[Terminal error or cancelled message]
```

## Request, action and verification

1. The classroom router validates the page and resolves selected element IDs. The session logs the user turn and publishes it before polling the queue.
2. The intent classifier, reference resolver and teaching controller choose a teaching directive, context and initial tool groups. Clear multi-part requests get quantity-aware verifiable deliverables (`TaskPlan`) without a planning model call. Direct questions keep the lightweight path with an adaptive `ExecutionBudget`.
3. `AgentOrchestrator` drives the provider turns via `stream_turn` and delegates tool rounds to `ToolRoundExecutor` (`whiteboard/agent/tool_round.py`). The runtime parses every tool argument in the turn before executing any tool from it. Providers can end with a DONE marker or a supported finish reason. HTTP and transport retries share two attempts per run and stop once the current attempt has emitted text.
4. The registry validates tool arguments. Tools run sequentially with timeouts and a run deadline. The configured maxSteps limits tool rounds, with a reserved final text round. Distinct call IDs permit intentional repeated writes.
5. Board writes commit with undo history before publishing. Render acknowledgements correlate element, revision, session, page, event and client. Batch outcomes record each element's render status. Completion checks (`verification.py` and `finalization.py`) discard evidence for deleted elements, invalidate confirmations for changed revisions, require every required deliverable and curve to succeed, and bound recovery by error category and progress. A write timeout ends tool execution for the turn because the write may have committed.
6. The last chat event records completion, partial work or error. The web client can opt into sequenced deltas with a full snapshot every eight events. The messages endpoint also returns the latest published sequence during an active stream. Terminal chat messages carry the entire result.

## Teaching continuity

The existing SQLite JSON columns hold versioned checkpoints referencing the original goal, lecture and step, hint policy, focus, PDF range and tool evidence. The student reply and its linked user turn commit together. On restart, the runtime can requeue a reply that has no assistant entry. It avoids automatically replaying turns that may have committed work.

Sending “Tiếp tục” can reuse the last partial checkpoint on the same page. The runtime reads current board data when building resumed context. The contextual reader filters focus IDs for deleted elements.

The search_documents tool accepts documentId, pageStart and pageEnd to retrieve indexed pages in batches of six. Results include original page numbers and text availability. The PDF completion check tracks retrieved text. Evaluation of the explanation remains a teaching responsibility. Markdown learner notes and structured records keep their storage format.

## Simulation updates

Use get_simulation_state to read stored parameters, the element revision and client-reported controls. Pass that revision to set_simulation_params for a stale-edit check. Matter, Mafs, Function Plot and Plotly share validation for creation and update. Arrays replace a complete parameter value. Mafs view-box axes and the first level of Plotly layout keys merge. Widgets report readiness from their own renderer. Plotly cleanup waits for its render promise and suppresses callbacks from disposed revisions.

## Extension and verification

- Add an intent predicate in pedagogy/intent.py and map the initial tools in agent_policy.py. Test concise Vietnamese variants and negation.
- Register a tool schema, policy group and handler together. Use the existing mutation and renderer helpers. Return durable element IDs for visual results.
- Add deterministic deliverable checks in agent/planning.py when a tool result can prove the requested action.
- Register native widgets with catalog entries and parameter rules. Test delayed initialization, rejected promises and revision changes in a browser.
- Implement compatible provider behavior in agent/provider.py and agent/streaming.py. Exercise its wire protocol using httpx.MockTransport. Live evaluation uses the selected provider separately.

See [Development and verification](development.md) and [Database and learning memory recovery](migrations.md).

## Audit checklist

| Priority | Path audited | Result |
| --- | --- | --- |
| P0 | SSE, tool execution and terminal chat | Validate errors, missing outcomes, truncation and terminal markers. Bound retries. |
| P0 | Native widget catalog, persistence and render readiness | Validate structured updates. Preserve separate persistence and renderer outcomes. |
| P0 | Student prompt, reply and restart | Save checkpoint fields and commit the continuation with prompt resolution. |
| P1 | Intent, execution, observation and completion | Contextual initial tools, visual and exercise goals, PDF retrieval coverage, bounded recovery. |
| P1 | Interrupted lesson | Resume from chat and lecture data. Semantic checks for worked examples and overall explanation quality remain open. |
| P2 | Context, documents and memory | Bound document and graph context, retrieve source ranges and require mastery evidence. OCR, per-concept coverage, and independent grading remain open. |
| P2 | Simulation control and spatial verification | Reuse relevant elements and check revisions and render events. General engine telemetry and automatic screenshot-based repair remain open. |
| P3 | Evaluation and performance | Deterministic, mocked and Chromium coverage. Live teaching evaluation is separate. |
