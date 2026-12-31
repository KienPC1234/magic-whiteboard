---
name: physics-simulator
description: Build interactive physics experiments with physically verified motion, vectors, SI units, and synchronized time plots. Use for mechanics, oscillations, waves, electromagnetism, optics, and thermodynamics.
---

# Physics Simulator

Use an interactive experiment to connect equations to observable behavior, especially when a learner needs to compare model assumptions such as drag versus no drag, or the small-angle approximation versus the nonlinear pendulum.

## Model and check

1. State the governing equations and assumptions, including which effects are ignored and which parameters are fixed. Check dimensions with Pint through `uv run` when the equations are complex.
2. Choose a stable numerical method. Avoid simple forward Euler for conservative systems such as pendulums, springs, or orbits. Use fourth-order Runge–Kutta, velocity Verlet, or symplectic Euler with a small fixed time step or substeps. Compare with an analytical solution or `scipy.integrate.solve_ivp` and check energy conservation where applicable.
3. Test physical benchmarks. For example, a drag-free projectile launched from y₀ = 0 travels farthest at 45° for fixed speed, and a simple pendulum's period increases at large amplitude.

## Build the interactive view

- Show motion on clearly marked axes with SI units. Use distinct, consistent colors for relevant toggleable vectors such as velocity, acceleration, gravity, tension, and friction.
- Provide Play, Pause, Step, Reset, and slower playback when applicable. Let the learner change key parameters such as launch speed, angle, gravity, mass, length, friction, and drag.
- Synchronize motion with plots such as x(t), y(t), v(t), or energy. Show formulas, model assumptions, and what the learner can infer from the result. Use their selected language.
- Save standalone HTML in `simulations/`. Share the link with two or three parameter changes the learner can try to test the model.

## References

- Examples in `simulations/projectile-motion.html` and `simulations/simple-pendulum.html`
- Unit and error checks in `.agents/skills/scientific-computing/SKILL.md`
- Interface guidance in `.agents/skills/interactive-learning/SKILL.md`
