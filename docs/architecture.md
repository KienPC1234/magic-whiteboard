# Magic Whiteboard architecture

The [classroom agent runtime](agent-runtime.md) describes tool execution, render checks, budgets and teaching checkpoints.

Magic Whiteboard runs as a local modular monolith. FastAPI serves the Vite production build and local assets. Browser mode and the PyWebView launcher use the same API, WebSocket, SQLite database, and learning memory directory.

```mermaid
flowchart LR
    React[React classroom] --> API[FastAPI routers]
    CLI[CLI and MCP] --> API
    React <--> WS[Realtime delivery and render acknowledgements]
    API --> DB[SQLite WAL]
    API --> Tutor[Provider session and tool registry]
    Tutor --> DB
    Tutor --> WS
    API --> WS
    API --> PDF[PDF worker process]
    PDF --> API
    DB --> Memory[Learning Markdown projections]
    Tutor --> Memory
```

## Runtime boundaries

| Boundary | Responsibilities | Entry points |
| --- | --- | --- |
| Application | HTTP boundary checks, application lifetime, routers, asset mounts | `whiteboard/server.py`, `context.py` |
| Board and history | Sessions, pages, element revisions, atomic batches, author-scoped undo and redo | `whiteboard/db.py`, `routers/board.py`, `replay.py` |
| Database | SQLite WAL connections, schema version, additive migrations and backup | `whiteboard/db.py`, `db_schema.py`, `db_lectures.py`, `db_learning.py` |
| Realtime | Ordered per-connection queues, delivery IDs and render wait correlation | `whiteboard/realtime.py`, `routers/ws.py`, `agent/render_wait.py` |
| Tutor | Provider streaming and request lifecycle | `whiteboard/openai_agent.py`, `agent_manager.py`, `agent/` |
| Tutor tools | Input schemas and policy, handler registry, board, drawing, lecture, simulation, study and resource operations | `whiteboard/agent_tool_schemas.py`, `agent_policy.py`, `tools/` |
| Learning | Structured records in SQLite and editable notes in Markdown | `whiteboard/db_learning.py`, `learning_sync.py`, `routers/learning.py` |
| Documents | Upload staging, isolated PDF processing, atomic document/page/element registration | `whiteboard/documents.py`, `pdf_service.py`, `routers/files.py` |
| Frontend | Application shell, board canvas and feature hooks for replay, file operations, keyboard input and connection lifecycle | `web/src/App.tsx`, `components/WhiteboardCanvas.tsx`, `hooks/` |
| Simulations | Catalog metadata, lazy native widgets, iframe SDK and local assets | `visualization-engine/core/registry.json`, `web/src/components/widgets/`, `simulations/` |

`server.py` creates the database, connection hub, tutor manager and PDF worker service. Routers use those application dependencies. SQLite transactions finish before the application enqueues committed board mutations. WebSocket senders process one ordered queue each. A client that exceeds queue capacity or the send deadline reconnects and refreshes persisted state. Broadcast remains workspace-wide for existing clients. The browser scopes board, chat and exercise events to its current session and page.

Render expectations use delivery ID, element ID, revision, session, page and client where available. Register an expectation before enqueuing its change. A socket receipt and a browser render are different acknowledgement statuses. Tool timeouts and cancellation clean up pending expectations.

Normal page switching requests a board and its active lecture together, then persists the active page. Session-level chat, prompt and exercise data load when opening or refreshing a session. The browser aborts superseded board requests and applies board mutations received while the snapshot request was in flight. Replay loads on demand and works on one page at a time.

## Extension points

- **Board feature**. Place durable mutations and revision checks in the board database transaction. Expose the operation through the board router, reuse it from the agent where appropriate, and publish events after commit.
- **Agent tool**. Add or change its OpenAI function schema, group and policy, then register the handler in the corresponding module under `whiteboard/tools/`. The executor rejects duplicate handlers and mismatches with the schema registry at import. Preserve the existing tool name when changing its implementation.
- **Simulation**. Add catalog metadata in `visualization-engine/core/registry.json`. A native entry references a `widgetKey` registered by a lazy React import in `WidgetRegistry.tsx`. An iframe entry uses a file under `simulations/` and the engine SDK. Match catalog defaults to supported controls and verify render acknowledgement when inserting a preset.
- **Learning feature**. Write structured progress through `db_learning.py`. Write editable notes through `learning_sync.py`. MCP uses the existing memory HTTP routes.
- **Migration**. Extend `db_schema.py` with an ordered, transactional upgrade and add a fixture for the previous schema. Use the backup and recovery procedure below. [Database and memory recovery](migrations.md)

User content under `memory/`, `lessons/`, `simulations/` and the local data directory can be part of an active classroom. `tools/board.py` and `tools/desktop_app.py` are launcher entry points. `.agents/skills/` is discovered dynamically, and `visualization-engine/` supplies runtime metadata, styling and iframe assets.

## Audit and remaining work

| Priority | Finding | Current behavior |
| --- | --- | --- |
| P0 | Learning exports overwrote editable content. A board batch could add an element to a page owned by another session. | Atomic Markdown replacements preserve notes. The persistence layer validates a page's session before writing. |
| P1 | Page navigation reloaded chat, progress, folders and replay. Replay read a window of events and skipped effective undo/redo mutations. | Page switching loads the active board and lecture, then persists the page. Replay requests the page's history when opened and validates the final board. |
| P1 | One slow WebSocket peer held up sends to other peers. PDF rasterization and text extraction ran on the event loop. | The realtime hub queues messages per connection. A PDF worker handles rasterization and indexing input while the API can serve requests. |
| P1 | `App.tsx` still coordinates navigation, lecture and chat state and renders much of the classroom shell. Some Canvas interactions still share component-local state. | Replay, file operations, shortcuts, connection lifecycle, drag geometry and formula layout have focused modules. Further decomposition should retain the state and event contracts. |
| P2 | Snapshot delivery still depends on workspace-wide events. Large board updates and replay can transfer substantial JSON. | Clients scope events and reconcile in-flight snapshots. Subscription negotiation, payload budgets and incremental replay checkpoints remain open. |
| P2 | The board database facade still contains session, board, history and document operations. | Schema and migrations have their own module. Existing Python interfaces remain usable. |
| P3 | The repository includes launchers, skills, fixtures, user content and runtime assets with filesystem and string-based references. | Cleanup removed redundant execution paths and an unused frontend request method. The referenced files and directories remain available. |
