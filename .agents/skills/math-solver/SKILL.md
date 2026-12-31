---
name: math-solver
description: Solve and verify math problems step by step with SymPy, NumPy, SciPy, or mpmath through uv run. Use for derivations, calculus, equation systems, matrices, probability, and checks of a learner's solution.
---

# Math Solver

1. Identify the known quantities, unknowns, domain, and assumptions. In hint or guided practice mode, offer the first useful hint and let the learner continue.
2. Verify the result before presenting it. Use SymPy for exact calculations, NumPy or SciPy for numerical checks, and mpmath for high precision. When useful, check by a different method, such as differentiating an antiderivative, substituting a solution into the original equation, or evaluating several representative points.
3. Explain why each important transformation helps. Distinguish exact results, such as fractions, radicals, π, and e, from decimal approximations. Use Unicode notation in the terminal and the classroom's KaTeX conventions in the web interface.
4. Offer a short way to check the result, such as testing a boundary case, checking units, or checking the sign. Use math-visualizer when a graph would make the reasoning clearer.

## Verification example

```powershell
uv run python -c "import sympy as sp; x = sp.Symbol('x'); f = x**2 * sp.sin(x); I = sp.integrate(f, (x, 0, sp.pi)); print('Exact:', I, 'Numeric:', I.evalf(8))"
```

## References

- Math display rules in `.agents/rules/math-formatting.md`
- Advanced numerical verification in `.agents/skills/scientific-computing/SKILL.md`
- Graphs and simulations in `.agents/skills/math-visualizer/SKILL.md`
