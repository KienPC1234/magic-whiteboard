# MagicBoard Foundation Widgets

Prefer these reusable JSON-driven **foundation primitives** over creating domain-specific widgets. Call specialized presets (via `get_simulation_catalog`) only when a built-in quantitative physics/calculus simulation is needed.

## Quick Selection Matrix

| Need | Tool / `simKey` | Context Returned to Tutor |
| --- | --- | --- |
| Short editable flow with selectable blocks | `add_flowchart` (`nodes`, `edges`) | Block IDs, labels, linked lecture step |
| Branching flows, sequence, state, class, ER, mindmap | `add_mermaid_diagram` (`title`, `source`) | Mermaid source (`flowchart`, `graph`, `sequenceDiagram`, `stateDiagram-v2`, `classDiagram`, `erDiagram`, `mindmap`; auto light/dark theme) |
| Discrete data, bar charts, comparisons, time series | `add_plot` (Recharts) | Title, axes, series, optional `referenceLines` |
| Custom 2D mechanics (inclined planes, springs, double pendulum, drag/throw, collisions) | `add_simulation("matter-scene")` | `bodies`, `constraints` (`rod`/`spring`), live energy & collision count |
| Cartesian plane, vectors, draggable points, 2D geometry | `add_simulation("mafs-scene")` | `curves`, `vectors`, `points` (with `movable`), `segments`, `circles` |
| Accurate continuous math, asymptotes (`1/x`, `tan`), implicit/parametric/polar, live tangents, deep zoom | `add_simulation("function-plot")` | `data` traces (`fn`, `fnType`, `closed`, `derivative`, `secants`) |
| Interactive 3D surfaces, 3D scatter, contours, heatmaps, WebGL large datasets | `add_simulation("plotly-chart")` | `data` traces (`surface`, `scatter3d`, `heatmap`, `contour`, `scattergl`), `layout` |
| Step-by-step walkthrough / algorithm trace | `add_simulation("step-sequence")` | Current step index, title, and body |
| Comparison table, data grid, matrix | `add_simulation("data-table")` | Highlighted row/col/cells, dimensions |
| Flashcard flip or multiple-choice quiz on board | `add_simulation("recall-card")` | Current item, selected answer, score |
| Interactive formula with parameter sliders | `add_simulation("formula-explorer")` | Current slider values and computed outputs |
| Built-in physics/calculus presets (pendulum, projectile, tangent, Riemann) | `get_simulation_catalog`, then `add_simulation` | Live simulation state |

Create the lecture explanation before inserting related visuals. Pass `lectureStepId` for multi-step lessons so clicking a block jumps to its step. Use `highlightIds` when a step explains an existing element.

## Compact JSON Schemas

### 1. `mafs-scene` (Descartes plane / vectors / draggable points)

```json
{
  "simKey": "mafs-scene",
  "title": "Vector sum",
  "params": {
    "viewBox": {"x": [-5, 5], "y": [-4, 4]},
    "curves": [{"fn": "sin(x)", "color": "#2563eb"}],
    "vectors": [{"from": [0, 0], "to": [2, 1.5], "label": "v"}],
    "points": [{"x": 1, "y": 2, "label": "P", "movable": true}]
  }
}
```

### 2. `function-plot` (D3 math plotter)

```json
{
  "simKey": "function-plot",
  "title": "Curve and tangent",
  "params": {
    "xDomain": [-5, 5],
    "yDomain": [-4, 4],
    "data": [{"fn": "1 / x"}, {"fn": "x^2 - 1", "derivative": {"fn": "2 * x", "updateOnMouseMove": true}}]
  }
}
```

### 3. `plotly-chart` (2D/3D WebGL scientific)

```json
{
  "simKey": "plotly-chart",
  "title": "3D Surface",
  "params": {
    "data": [{"type": "surface", "z": [[0, 0.5, 0], [0.5, 1, 0.5], [0, 0.5, 0]]}],
    "layout": {}
  }
}
```

### 4. `step-sequence`

```json
{
  "simKey": "step-sequence",
  "title": "Solving steps",
  "params": {
    "index": 0,
    "steps": [
      {"title": "Read input", "body": "Identify givens and constraints."},
      {"title": "Transform", "body": "Isolate variable.", "code": "2x = 8 => x = 4"}
    ]
  }
}
```

### 5. `data-table`

```json
{
  "simKey": "data-table",
  "title": "Search complexity",
  "params": {
    "mode": "compare",
    "headers": ["Criterion", "Linear", "Binary"],
    "rows": [["Sorted input?", "No", "Yes"], ["Time", "O(n)", "O(log n)"]],
    "highlightRow": 1,
    "highlightCells": [{"row": 1, "col": 2, "color": "#10b981"}]
  }
}
```

For matrices, set `"mode": "matrix"`, omit `headers`, and pass `rows` (max 40 rows x 16 cols).

### 6. `recall-card`

```json
{
  "simKey": "recall-card",
  "title": "Quick quiz",
  "params": {
    "mode": "quiz",
    "index": 0,
    "items": [{"prompt": "d/dx (x^3) = ?", "options": ["x^2", "3x^2", "3x", "x^3/3"], "answerIndex": 1, "explanation": "Power rule."}]
  }
}
```

For flashcards, set `"mode": "flashcard"` with `{prompt, answer, hint?, explanation?, lang?}` (max 32 items).

### 7. `formula-explorer`

```json
{
  "simKey": "formula-explorer",
  "title": "Ohm's Law",
  "params": {
    "formulaNote": "I = U / R, P = U^2 / R",
    "sliders": [
      {"key": "U", "label": "Voltage U", "min": 1, "max": 24, "step": 0.5, "value": 12, "unit": "V"},
      {"key": "R", "label": "Resistance R", "min": 1, "max": 20, "step": 0.5, "value": 4, "unit": "Ohm"}
    ],
    "outputs": [
      {"label": "Current I", "expr": "U / R", "unit": "A", "digits": 2},
      {"label": "Power P", "expr": "(U * U) / R", "unit": "W", "digits": 2}
    ]
  }
}
```

Safe expression evaluator supports `+ - * / ^`, parentheses, `pi`/`e`, `sin, cos, tan, asin, acos, atan, sqrt, abs, exp, log, log10, pow, min, max, floor, ceil, round`, and slider keys.

## State Update Rules

- All foundation widgets use `useSimulationParams`: small `set_simulation_params` patches **merge** cleanly into existing state without wiping `steps`, `rows`, `items`, `sliders`, `curves`, or `data`.
- `PlotWidget` (Recharts) handles numeric or categorical axes, filters non-finite scatter points, toggles series on legend click, and supports `referenceLines` / `referenceAreas`.
- `MermaidWidget` rejects `%%{` directives and caps source at 8,000 chars.

## Adding New Widgets

Check if `mafs-scene`, `function-plot`, `plotly-chart`, `step-sequence`, `data-table`, `recall-card`, `formula-explorer`, `add_plot`, or `add_mermaid_diagram` already covers the use case before adding a widget. If a custom simulation is required, register it lazily in [WidgetRegistry.tsx](../web/src/components/widgets/WidgetRegistry.tsx) using `useSimulationParams` and declare it in [registry.json](../visualization-engine/core/registry.json). Mark single-lesson presets with `catalog: "legacy"`.
