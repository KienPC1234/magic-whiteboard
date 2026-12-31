---
name: math-visualizer
description: Create interactive graphs, diagrams, and simulations for algebra, calculus, linear algebra, and probability using standalone Canvas/SVG, KaTeX, Matplotlib, or Plotly.
---

# Math Visualizer

Use a visualization when the learner asks to see a graph or simulation, or when it helps explain a relationship that is hard to describe in prose. Examples include function transformations, intersections, secants approaching tangents, signed areas, eigendirections, vector fields, gradient descent, sampling distributions, and regression.

## Choose a format

1. Prefer standalone HTML in `simulations/` or `visualizations/`. Use Canvas or SVG and KaTeX with readable fallback text when offline. The learner can open the file directly.
2. Use Matplotlib through `uv run python ...` for static figures or scientific graphs and export sharp PNG or SVG to `visualizations/`.
3. Use Plotly for interactive 3D when suitable, with `uv sync --extra viz`. Use Manim for requested longer animations, with `uv sync --extra animation`.

## Design and verify

- Put current numeric values beside sliders. When motion matters, include Play, Pause, and Reset. Provide graph pan and zoom where useful, plus representative example settings the learner can select.
- Display the formula and current output. Include exact values for comparison when available. Label axes, units, guides, and series in the learner's selected language. Keep the layout readable at different screen sizes.
- Check signs, domains, and numeric results with SymPy or NumPy through `uv run`. Check embedded JavaScript syntax with `node --check`.
- Share a directly usable file link. Name a few specific things to watch as a parameter changes. For a derivative demo, point to how the secant approaches the tangent as h approaches zero.

## References

- Shared HTML base in `templates/interactive-base.html`
- Sample simulations in `simulations/derivative-tangent.html` and `simulations/riemann-sum.html`
- Interface guidance in `.agents/skills/interactive-learning/SKILL.md`
