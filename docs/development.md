# Development and verification

Use Python 3.12 or newer, `uv`, Node.js and npm. Install from the repository root.

```powershell
uv sync --locked --extra dev
npm --prefix web ci
npm --prefix web run build
```

Run the classroom in browser or desktop mode.

```powershell
uv run classroom
uv run classroom --desktop
uv run classroom doctor
uv run classroom stop
```

For frontend development, keep the local backend listening on port 8765 and run Vite in a separate terminal.

```powershell
uv run classroom --no-open
npm --prefix web run dev
```

To use an isolated directory, set `WHITEBOARD_DATA_DIR`, `WHITEBOARD_MEMORY_DIR` and optionally `WHITEBOARD_ENV_FILE` before launching. `WHITEBOARD_HOST` defaults to `127.0.0.1`. Keep `WHITEBOARD_PORT` at `8765` when using the default Vite proxy.

## Automated checks

```powershell
uv run ruff check whiteboard tools scripts tests
uv run pytest -q
npm --prefix web run typecheck
npm --prefix web run build
uv run playwright install chromium
uv run python tests/e2e_refactor_flows.py
uv run python tests/e2e_render_readiness.py
uv run python tests/e2e_pdf_lesson.py
uv run python tests/e2e_board_widgets.py
```

Pytest collects `tests/` and redirects default database, uploads, configuration and memory into temporary directories. The browser regression script needs a built frontend and runs a temporary localhost server. The smoke and scenario scripts in `tests/` use mocked providers. Their default screenshot locations live under `outputs/`.

## Performance checks

```powershell
uv run python scripts/benchmark_board_navigation.py
uv run python scripts/benchmark_board_navigation.py --dist C:/path/to/another/build
uv run python scripts/benchmark_whiteboard.py
uv run python scripts/benchmark_tutor_runtime.py --repeat 5
```

The browser benchmark uses standard Chromium at 1440×900, alternate page switches after two warm-up samples, and synthetic classroom status updates. It counts the initial JavaScript entry and module preloads and reports compressed and uncompressed byte sizes. The status sample uses the React DevTools commit hook to observe whether the canvas performed React work. It measures React commits rather than frame rendering time. Use the same dependencies, hardware and browser settings to compare consecutive runs.

### Refactor measurements

The browser comparison used Chromium 161 on the same Windows machine and the same temporary backend. The baseline frontend came from commit `60d42cf`. There were six measured page switches per frontend and twenty classroom status updates.

| Metric | Baseline | Refactor |
| --- | ---: | ---: |
| Requests per page switch | 11 | 2 |
| Median page switch | 263.8 ms | 151.8 ms |
| Initial JavaScript including module preloads | 1,655,177 B | 1,146,893 B |
| Initial JavaScript, summed gzip size | 501,797 B | 359,390 B |
| Commits with canvas React work per 20 status updates | 20 | 0 |

The database benchmark exercised 100, 500, 1,000 and 5,000 element boards on temporary SQLite databases. The 5,000-element read median was 559.22 ms before and 383.93 ms after. The 50-element batch median on that board was 118.59 ms before and 95.55 ms after. Undo was 51.28 ms before and 46.26 ms after. The runs overlapped other local verification, so these results are diagnostic samples rather than isolated estimates. The database increased from 17,308 KiB to 17,708 KiB for that dataset with the additional history information.
