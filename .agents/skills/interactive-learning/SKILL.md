---
name: interactive-learning
description: Build interactive lessons, virtual experiments, and simulations with SimSDK or a suitable standalone tool.
---

# Interactive Learning

## Reuse existing visualizations

Pick a preset based on what the learner needs to observe. Use Matter.js for 2D motion and Mafs for functions, waves, and vectors. Use `mafs-function-transform` with `family`, `a`, `h`, and `k` for translating, stretching, or reflecting a graph. See [the board workflow](../../../docs/whiteboard-agent.md#low-step-simulations). Use the SimSDK template for a new phenomenon.

## Choose a format

1. **Embedded Whiteboard simulation:** start from `visualization-engine/templates/sim-template.html`. Use `/engine/core/sim-sdk.js` (v1.2.0) and `/engine/core/sim-theme.css` for high-DPI Canvas, resizing, dark mode, controls, and two-way `postMessage`.
2. **Standalone HTML:** when the file must work directly from disk, bundle the needed CSS/JS and provide a math-rendering fallback when KaTeX cannot load.
3. **Plotly Interactive HTML:** use for 3D plots, multivariate surfaces, or large datasets (`uv sync --extra viz`).
4. **Marimo:** combine explanations, sliders, and reactive Python (`uv sync --extra interactive`, then `uv run marimo edit notebooks/<file>.py`).
5. **Jupyter:** use for cell-by-cell data science or AI practice (`uv run jupyter lab`).
6. **Streamlit:** use for a multi-page local app (`uv run streamlit run simulations/<app>.py`).
7. **Manim:** use for frame-by-frame mathematical animations (`uv sync --extra animation`).

## Whiteboard integration

- Register the simulation in `visualization-engine/core/registry.json` with `id`, `category`, `title`, `url`, `parameters`, and `supportsPostMessage: true`.
- Bind `SimSDK.bindBridge(SIM_ID, onAction, getState)`. Send `bridge.emitState(snapshot())` after learner actions so chat receives `activeSimStates`.
- Use `SimSDK.createControls(...)` and call `controls.sync()` after a `wb_sim_action` from the lecture or AI.
- In Canvas, read `document.documentElement.getAttribute("data-theme") === "dark"` and keep labels, grids, and lines readable in both themes.

## Interaction and verification

Give the Canvas or SVG most of the space. Keep controls and measurements easy to find and make the layout work inside an iframe at 780 px or narrower. Render labels in the learner's language and use KaTeX where appropriate.

- Blue (`#2563eb` / `#60a5fa` in dark mode): primary function, path, or model.
- Orange and red (`#ea580c` / `#dc2626`): tangents, force and acceleration vectors, or approximations.
- Green (`#16a34a`): velocity vectors, positive areas, or verified results.
- Purple (`#7c3aed`): kinetic energy, secondary quantities, or comparison lines.

Exercise every control and replace placeholders with working behavior. Handle `devicePixelRatio` through `SimSDK.setupCanvas` and check the script with `node --check`.

## References

- Runtime: `visualization-engine/README.md`
- Embedded template: `visualization-engine/templates/sim-template.html`
- Registry: `visualization-engine/core/registry.json`
- Standalone template: `templates/interactive-base.html`
- Example: `lessons/calculus-fundamental-theorem.html`
