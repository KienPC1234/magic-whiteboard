# AI Classroom (Personal STEM Learning Workspace)

A local AI classroom (Web / Desktop) focused on **quantitative STEM (Mathematics, Physics, Probability & Statistics)**, combining a real-time collaborative whiteboard, synchronized Lecture Script, isolated Python verification sandbox (SymPy/NumPy/SciPy/Pint), a unified simulation library (native React widgets + HTML5 simulations), and a structured practice and spaced-repetition (SRS) loop.

## Agent Guide

See [Whiteboard Agent Guide](docs/whiteboard-agent.md) for reading board selections, writing structured annotations, importing textbook PDFs/images, inserting and controlling Matter.js / Mafs simulations, and using `ask_student` pauses.

## Quick Start

```powershell
uv sync
uv run classroom                 # Start server and open browser (http://127.0.0.1:8765)
uv run classroom --desktop       # Launch native desktop window (pywebview)
uv run classroom doctor          # Check environment, LLM config, registry, and web build
uv run classroom stop            # Stop server and agent
```

## Architecture

| Component | Path | Role |
| :--- | :--- | :--- |
| Backend API & WebSocket | `whiteboard/server.py`, `whiteboard/routers/` | FastAPI + SQLite WAL (`db.py`, `db_lectures.py`, `db_learning.py`), sessions, whiteboard elements, lectures, document import, practice, SRS, and `element_ack` |
| Shared Config & Lifecycle | `whiteboard/config.py`, `whiteboard/classroom_cli.py`, `whiteboard/cli_entry.py` | Single source of truth for host, port, base URL, and allowed local origins |
| AI Agent Core | `whiteboard/openai_agent.py`, `whiteboard/agent_manager.py`, `whiteboard/agent_protocol.py`, `whiteboard/agent_tool_schemas.py`, `whiteboard/agent_skills.py` | Streaming OpenAI-compatible tool-calling loop (DeepSeek/OpenAI/Ollama), persistent `agy` CLI backend, and MCP server (`whiteboard/mcp_server.py`) |
| Python Math Sandbox | `whiteboard/math_sandbox.py` | Isolated subprocess execution (`python -I`, AST import allowlist, POSIX `RLIMIT_AS`/`RLIMIT_CPU` caps) for SymPy/NumPy/SciPy/mpmath/Pint verification |
| Unified Simulation Registry | `visualization-engine/core/registry.json`, `whiteboard/registry.py` | Shared catalog for native React widgets (`matter-physics`, `mafs-wave`, heat-engine widgets) and HTML5 simulations |
| Frontend AI Classroom | `web/src/` | Whiteboard Canvas, Lecture Script, Practice panel, parallel AI Chat dock, textbook PDF/image import (with page range + clipboard paste), Learning Dashboard, and session wrap-up |
| Learning Memory | `data/whiteboard.db` -> `memory/*.md` | SQLite is the source of truth (`learner_profile`, `topic_mastery`, `exercises`, `review_items`), synced to Markdown via `whiteboard/learning_sync.py` |

## Document & Image Import

- **Images (`png`, `jpg`, `jpeg`, `webp`)**: Aspect ratio is preserved automatically using Pillow, fitted up to 640px max side. Supports file picker, drag-and-drop, and `Ctrl+V` clipboard paste directly onto the board.
- **Textbook PDFs**: Supports optional `page_range` (for example `1-5,8`) with a default rasterization cap of 20 pages per import (max 50) to keep large textbooks fast. Full text is still extracted across all pages so the AI can query any page via `search_documents`.
- **New Lesson Modal**: Attach an image or textbook PDF directly when creating a lesson; with auto-teach enabled, the file imports first and its metadata is attached to the initial AI tutoring request.

## Testing & Development

```powershell
# Lint and backend tests
uv run ruff check whiteboard tools scripts tests
uv run pytest tests/test_agent_loop.py tests/test_agent_tools.py tests/test_restructure_core.py tests/test_security_and_export.py tests/test_simulation_integration.py -q

# Frontend typecheck and production build
npm --prefix web run typecheck
npm --prefix web run build
```
