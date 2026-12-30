"""Isolated Python verification sandbox for math & physics calculations.

Enforces AST-level import/builtin restrictions and executes in a short-lived
isolated Python subprocess (`python -I`) inside a temporary working directory.
"""

from __future__ import annotations

import ast
import asyncio
import json
import sys
import tempfile
import time
from typing import Any

ALLOWED_MODULES: frozenset[str] = frozenset(
    {
        "math",
        "cmath",
        "fractions",
        "decimal",
        "statistics",
        "sympy",
        "numpy",
        "scipy",
        "mpmath",
        "pint",
        "json",
        "itertools",
        "functools",
        "collections",
        "heapq",
        "bisect",
        "re",
        "string",
        "random",
        "typing",
        "dataclasses",
        "array",
        "copy",
    }
)

FORBIDDEN_CALL_NAMES: frozenset[str] = frozenset(
    {
        "open",
        "exec",
        "eval",
        "compile",
        "__import__",
        "input",
        "breakpoint",
        "globals",
        "locals",
        "vars",
        "getattr",
        "setattr",
        "delattr",
        "memoryview",
    }
)

MAX_CODE_LENGTH = 8000
MAX_OUTPUT_CHARS = 12000
DEFAULT_TIMEOUT_SECONDS = 6.0
MAX_TIMEOUT_SECONDS = 15.0


def validate_sandbox_code(code: str) -> str | None:
    """Return an error message if code violates sandbox AST rules, else None."""
    if not code or not code.strip():
        return "Code kiểm chứng đang trống."
    if len(code) > MAX_CODE_LENGTH:
        return f"Code vượt quá giới hạn {MAX_CODE_LENGTH} ký tự."
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        return f"Lỗi cú pháp Python tại dòng {exc.lineno}: {exc.msg}"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".", 1)[0]
                if root_mod not in ALLOWED_MODULES:
                    return f"Không được phép import module '{alias.name}' trong sandbox toán học."
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                return "Không cho phép relative import trong sandbox."
            root_mod = (node.module or "").split(".", 1)[0]
            if root_mod not in ALLOWED_MODULES:
                return f"Không được phép import từ module '{node.module}' trong sandbox toán học."
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr.endswith("__"):
            return f"Không cho phép truy cập thuộc tính nội bộ '{node.attr}'."
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_CALL_NAMES:
            return f"Không cho phép sử dụng hàm/biểu tượng '{node.id}' trong sandbox."
    return None


_RUNNER_TEMPLATE = r"""
import contextlib
import io
import json
import sys
import traceback

try:
    import resource
    # Cap address space (512 MB) and CPU time (10s) on POSIX platforms.
    _MEM_LIMIT = 512 * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (_MEM_LIMIT, _MEM_LIMIT))
    resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
except (ImportError, ValueError, OSError):
    pass

code = sys.stdin.read()
stdout_buf = io.StringIO()
ns = {"__name__": "__main__"}

try:
    with contextlib.redirect_stdout(stdout_buf):
        exec(compile(code, "<math_sandbox>", "exec"), ns, ns)
    result_obj = ns.get("result", None)
    result_str = None
    result_latex = None
    if result_obj is not None:
        result_str = repr(result_obj)
        try:
            import sympy as _sp
            if isinstance(result_obj, _sp.Basic):
                result_latex = _sp.latex(result_obj)
        except Exception:
            pass
    payload = {
        "ok": True,
        "stdout": stdout_buf.getvalue(),
        "result": result_str,
        "resultLatex": result_latex,
    }
except Exception:
    payload = {
        "ok": False,
        "stdout": stdout_buf.getvalue(),
        "error": traceback.format_exc(limit=4),
    }

sys.stdout.write(json.dumps(payload, ensure_ascii=False))
"""


async def run_math_sandbox(code: str, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    """Validate and execute math/physics verification code in an isolated subprocess."""
    err = validate_sandbox_code(code)
    if err:
        return {"ok": False, "error": err, "stdout": "", "durationMs": 0}

    timeout = max(1.0, min(float(timeout_seconds), MAX_TIMEOUT_SECONDS))
    started = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix="math_sandbox_") as tmpdir:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-c",
            _RUNNER_TEMPLATE,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=tmpdir,
        )
        try:
            out_bytes, err_bytes = await asyncio.wait_for(
                proc.communicate(code.encode("utf-8")),
                timeout=timeout,
            )
        except TimeoutError:
            try:
                proc.kill()
                await proc.wait()
            except ProcessLookupError:
                pass
            return {
                "ok": False,
                "error": f"Quá thời gian thực thi ({timeout:.1f}s).",
                "stdout": "",
                "durationMs": int((time.perf_counter() - started) * 1000),
            }

    dur_ms = int((time.perf_counter() - started) * 1000)
    raw_out = out_bytes.decode("utf-8", errors="replace").strip()
    raw_err = err_bytes.decode("utf-8", errors="replace").strip()

    if not raw_out:
        return {
            "ok": False,
            "error": raw_err[:MAX_OUTPUT_CHARS] or f"Tiến trình thoát với mã {proc.returncode}.",
            "stdout": "",
            "durationMs": dur_ms,
        }

    try:
        parsed = json.loads(raw_out)
    except json.JSONDecodeError:
        return {
            "ok": False,
            "error": (raw_err or raw_out)[:MAX_OUTPUT_CHARS],
            "stdout": raw_out[:MAX_OUTPUT_CHARS],
            "durationMs": dur_ms,
        }

    parsed["stdout"] = str(parsed.get("stdout") or "")[:MAX_OUTPUT_CHARS]
    if parsed.get("error"):
        parsed["error"] = str(parsed["error"])[:MAX_OUTPUT_CHARS]
    parsed["durationMs"] = dur_ms
    return parsed
