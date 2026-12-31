---
name: classroom-launcher
description: Launch, resume, inspect, or stop the Persistent AI Classroom and its browser workspace.
---

# Classroom Launcher

- Launch the backend, restore the session, and open the browser: `uv run classroom`
- Restore the most recent session: `uv run classroom resume`
- Inspect the server and persistent agent, including process and conversation IDs: `uv run classroom status`
- Check dependencies and the local build (`agy`, `uv`, `web/dist`, SQLite): `uv run classroom doctor`
- Stop the classroom: `uv run classroom stop`

When asked to open the classroom, run the launch command, verify readiness, and tell the learner where to continue the conversation in the browser.
