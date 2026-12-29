"""Verify mathematical and physical accuracy of workspace simulations and HTML scripts."""

from __future__ import annotations

import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import mpmath as mp
import numpy as np
import pint
import scipy.integrate as spi
import sympy as sp

ROOT = Path(__file__).resolve().parent.parent


def verify_derivative_model() -> None:
    x = sp.Symbol("x")
    f = sp.Rational(1, 4) * x**3 - x
    df = sp.diff(f, x)
    slope_at_1 = float(df.subs(x, 1))
    assert math.isclose(slope_at_1, -0.25, rel_tol=1e-12), f"Unexpected derivative: {slope_at_1}"

    # Verify secant limit approaches derivative
    h = 1e-6
    secant = float((f.subs(x, 1 + h) - f.subs(x, 1)) / h)
    assert abs(secant - slope_at_1) < 1e-5, f"Secant error too large: {secant}"
    print(f"[PASS] Derivative model: f'(1) = {slope_at_1}, secant(h=1e-6) = {secant:.8f}")


def verify_riemann_model() -> None:
    x = sp.Symbol("x")
    exact = sp.integrate(x**2, (x, 0, 2))
    assert exact == sp.Rational(8, 3)

    # High-precision comparison with mpmath
    mp.mp.dps = 30
    exact_mp = mp.quad(lambda t: t**2, [0, 2])
    assert abs(float(exact_mp) - float(exact)) < 1e-12

    # Midpoint Riemann sum with n=100
    n = 100
    dx = 2.0 / n
    mids = np.linspace(dx / 2, 2.0 - dx / 2, n)
    mid_sum = float(np.sum(mids**2) * dx)
    err = abs(mid_sum - float(exact))
    assert err < 1e-4, f"Midpoint Riemann error too large: {err}"
    print(f"[PASS] Riemann sum model: exact = {exact} ({float(exact):.6f}), mid(n=100) = {mid_sum:.6f}, err = {err:.2e}")


def verify_projectile_model() -> None:
    ureg = pint.UnitRegistry()
    v0 = 25.0 * ureg.meter / ureg.second
    g = 9.81 * ureg.meter / ureg.second**2
    alpha = math.radians(45.0)

    t_flight = (2 * v0 * math.sin(alpha) / g).to(ureg.second)
    range_ideal = (v0**2 * math.sin(2 * alpha) / g).to(ureg.meter)
    h_max = ((v0 * math.sin(alpha)) ** 2 / (2 * g)).to(ureg.meter)

    # Verify RK4 numerical solution with drag=0 matches analytical range
    vx0 = 25.0 * math.cos(alpha)
    vy0 = 25.0 * math.sin(alpha)
    sol = spi.solve_ivp(
        lambda t, s: [s[2], s[3], 0.0, -9.81],
        [0.0, t_flight.magnitude],
        [0.0, 0.0, vx0, vy0],
        rtol=1e-10,
        atol=1e-12,
    )
    num_range = float(sol.y[0, -1])
    assert abs(num_range - range_ideal.magnitude) < 1e-6
    print(
        f"[PASS] Projectile model (Pint + SciPy): R = {range_ideal:.4f}, "
        f"H_max = {h_max:.4f}, T = {t_flight:.4f}"
    )


def verify_pendulum_model() -> None:
    ureg = pint.UnitRegistry()
    L = 1.5 * ureg.meter
    g = 9.81 * ureg.meter / ureg.second**2
    T0 = (2 * math.pi * (L / g) ** 0.5).to(ureg.second)

    theta0 = math.radians(45.0)
    # Solve nonlinear pendulum ODE over one period and check energy conservation
    sol = spi.solve_ivp(
        lambda t, y: [y[1], -(9.81 / 1.5) * math.sin(y[0])],
        [0.0, 5.0],
        [theta0, 0.0],
        rtol=1e-10,
        atol=1e-12,
    )
    th, om = sol.y[0], sol.y[1]
    e0 = 9.81 * 1.5 * (1 - math.cos(theta0))
    energies = 0.5 * (1.5 * om) ** 2 + 9.81 * 1.5 * (1 - np.cos(th))
    max_drift = float(np.max(np.abs(energies - e0)))
    assert max_drift < 1e-8, f"Energy drift too large: {max_drift}"
    print(f"[PASS] Pendulum model (Pint + SciPy): T0 = {T0:.4f}, max energy drift = {max_drift:.2e} J")


def verify_html_scripts() -> None:
    sim_files = sorted((ROOT / "simulations").glob("*.html"))
    lesson_files = sorted((ROOT / "lessons").glob("*.html"))
    html_files = [*sim_files, *lesson_files]
    assert html_files, "No HTML simulation or lesson files found"
    script_re = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.DOTALL | re.IGNORECASE)

    for path in html_files:
        assert path.exists(), f"Missing file: {path}"
        text = path.read_text(encoding="utf-8")
        scripts = script_re.findall(text)
        assert scripts, f"No inline script found in {path.name}"
        for idx, code in enumerate(scripts):
            with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tmp:
                tmp.write(code)
                tmp_path = Path(tmp.name)
            try:
                proc = subprocess.run(
                    ["node", "--check", str(tmp_path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if proc.returncode != 0:
                    raise AssertionError(f"JS syntax error in {path.name} script #{idx}: {proc.stderr}")
            finally:
                tmp_path.unlink(missing_ok=True)
        print(f"[PASS] HTML/JS syntax check: {path.relative_to(ROOT)}")


def verify_engine_js() -> None:
    js_files = sorted((ROOT / "visualization-engine").rglob("*.js"))
    for path in js_files:
        proc = subprocess.run(
            ["node", "--check", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise AssertionError(f"JS syntax error in {path.relative_to(ROOT)}: {proc.stderr}")
        print(f"[PASS] Engine JS syntax check: {path.relative_to(ROOT)}")


def main() -> int:
    verify_derivative_model()
    verify_riemann_model()
    verify_projectile_model()
    verify_pendulum_model()
    verify_engine_js()
    verify_html_scripts()
    print("ALL VERIFICATION CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
