# Visualization Engine

See [MagicBoard widget authoring](../docs/board-widgets.md) for the core tool choices, declarative step sequences, and registry conventions.

Shared runtime for interactive simulations under `simulations/`, served by FastAPI at `/engine` (with the starter template at `/engine/templates/sim-template.html`).

## Core Files

- `core/sim-sdk.js` (`v1.2.0`): Zero-dependency JS SDK exposed on `window.SimSDK`:
  - `SimSDK.setupCanvas(canvas, onResize)`: Automatic DPR scaling with `ResizeObserver`.
  - `SimSDK.rk4Step(state, t, dt, deriv)`: Shared RK4 ODE integrator.
  - `SimSDK.drawGrid(ctx, w, h, step, color)`: Background grid rendering.
  - `SimSDK.drawAxes(ctx, w, h, opts)`: Coordinate axes with labels.
  - `SimSDK.drawArrow(ctx, x1, y1, x2, y2, opts)`: Vector arrows.
  - `SimSDK.drawSeries(ctx, points, mapX, mapY, opts)`: Polyline series plotting.
  - `SimSDK.applyTheme(theme)`: Sets `data-theme="dark" | "light"` on `documentElement`.
  - `SimSDK.bindBridge(simId, onAction, getState)`: Same-origin bidirectional `postMessage` bridge returning `{ emitState, setTheme }`.
  - `SimSDK.createControls(container, schema, state, onChange)`: Generates `range` and `select` controls and returns `{ sync }` to keep UI aligned with AI or Lecture Script updates.
- `core/studio-tokens.css`: Shared color, surface, and typography tokens matching the Whiteboard UI.
- `core/sim-theme.css`: Layout and theming for simulation canvas, controls, and KPI readouts in light and dark modes.
- `core/registry.json` (`v1.2.0`): Unified catalog of reusable simulations, parameter schemas, `templateUrl`, and `supportsPostMessage` flags.
- `templates/sim-template.html`: Starter HTML template with KaTeX, dark mode, KPI cards, `createControls`, and bidirectional sync.

See the [Whiteboard Agent Guide](../docs/whiteboard-agent.md) for tool calls and lecture action button examples.

## Native React Widgets in Whiteboard

All native widgets share a unified `{ dark, initialState, externalState, onStateChange }` prop contract through `WidgetRegistry.tsx`.

- **Matter.js** (`matter-physics`): Fixed-timestep 2D pendulum, projectile, and collision simulations displaying height and speed in SI units.
- **Mafs** (`mafs-wave`): Interactive oscillations, waves, vector addition, and `mafs-function-transform` (`y = a*f(x - h) + k`).
- **Heat Engine Widgets** (`heat-engine-flow`, `heat-engine-piston`, `four-stroke-engine`): Interactive thermodynamics flow, gas piston particles, and 4-stroke PV cycle.
- **Code & Recall Widgets** (`code-trace`, `flashcard-audio`): Step-by-step code tracing and audio flashcards.

Lecture action buttons can target either a simulation key or a specific board element ID. Each widget reports state keyed by element ID so AI chat can distinguish multiple instances.

## Bidirectional `postMessage` Contract

| Direction | `type` | Primary Payload | Purpose |
| --- | --- | --- | --- |
| Whiteboard -> Sim | `wb_sim_action` | `{ target, params }` | Control a simulation by `simKey`, `simId`, or `src` |
| Whiteboard -> Sim | `wb_sim_theme` | `{ theme: "light" \| "dark" }` | Sync light/dark theme |
| Sim -> Whiteboard | `wb_sim_ready` | `{ simId, state }` | Signal iframe readiness and initial state |
| Sim -> Whiteboard | `wb_sim_state` | `{ simId, state }` | Report throttled (120ms) parameter updates into `activeSimStates` for AI context |

## Adding a New HTML5 Simulation

1. Copy `visualization-engine/templates/sim-template.html` to `simulations/<simulation-name>.html`.
2. Change `SIM_ID` and declare the control `schema` for `SimSDK.createControls`.
3. Call `bridge.emitState(snapshot())` inside `onChange` and action button handlers.
4. Register the entry in `visualization-engine/core/registry.json` (include `parameters` and `supportsPostMessage: true`).
5. Syntax-check inline `<script>` JS with `node --check`.
