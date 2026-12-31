---
name: scientific-computing
description: Verify numerical and symbolic results, solve differential equations, check physical units, and analyze error using SymPy, NumPy, SciPy, mpmath, Pandas, and Pint through uv run.
---

# Scientific Computing

Run computations and verify results when solving complicated equations, improper integrals, Taylor series, ODEs, or large systems, or when an experiment needs dimensional analysis, statistical inference, Monte Carlo simulation, regression, or a numerical reference for HTML and JavaScript simulations.

## Workflow

1. Choose a tool for the calculation.
   - Use SymPy for exact symbolic calculations, limits, series, algebraic solutions, and symbolic matrices.
   - Use NumPy for array calculations, numerical linear algebra, Fourier transforms, and random sampling.
   - Use SciPy for ODEs (`scipy.integrate.solve_ivp`), optimization, numerical integration (`scipy.integrate.quad`), or statistical distributions.
   - Use mpmath when float64 precision is insufficient. Set precision explicitly, for example `mp.dps = 50`.
   - Use Pint to verify dimensions or convert units and Pandas for tabular experiment data.
2. Run quick checks with `uv run python -c "..."`. For longer or reusable analysis, save a script under `tools/` or `outputs/` and run it through `uv run`.
3. Cross-check with an independent method where practical. Distinguish an exact solution, such as π²/6, from an approximation and its error estimate. State model assumptions and convergence conditions. Report the output you actually observed.

## Unit check example

```powershell
uv run python -c "import pint; u = pint.UnitRegistry(); L = 1.0*u.meter; g = 9.81*u.meter/u.second**2; T = 2*3.141592653589793*(L/g)**0.5; print(T.to('second'))"
```

## References

- Environment rules in `.agents/rules/uv-environment.md`
- Example verification script at `tools/verify_demos.py`
- Math practice in `.agents/skills/math-solver/SKILL.md`
