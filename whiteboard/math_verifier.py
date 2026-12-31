"""Typed mathematical answer verification engine for Magic Whiteboard.

Provides safe, non-eval parsing and semantic equivalence checking using SymPy
and Pint. Student input is strictly validated against injection patterns and
parsed with an explicit whitelist instead of Python ``eval``/``exec``.
"""

from __future__ import annotations

import asyncio
import cmath
import logging
import math
import re
import tokenize
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import pint
import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

DEFAULT_ABS_TOL = 1e-6
DEFAULT_REL_TOL = 1e-5
DEFAULT_TIMEOUT_SEC = 5.0
MAX_INPUT_LENGTH = 500

_LOGGER = logging.getLogger(__name__)
_SYMPY_EVAL_ERRORS = (TypeError, ValueError, ArithmeticError, sp.SympifyError)
_VERIFY_RUNTIME_ERRORS = (
    TypeError,
    ValueError,
    ArithmeticError,
    SyntaxError,
    tokenize.TokenError,
    sp.SympifyError,
    pint.PintError,
    RuntimeError,
    RecursionError,
)


class Verdict(str, Enum):
    CORRECT = "CORRECT"
    INCORRECT = "INCORRECT"
    PARTIALLY_CORRECT = "PARTIALLY_CORRECT"
    UNVERIFIABLE = "UNVERIFIABLE"
    INVALID_INPUT = "INVALID_INPUT"
    VERIFICATION_ERROR = "VERIFICATION_ERROR"


@dataclass
class VerificationResult:
    verdict: Verdict
    is_correct: bool
    explanation: str
    answer_type: str
    normalized_student: str
    normalized_expected: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict.value,
            "isCorrect": self.is_correct,
            "explanation": self.explanation,
            "answerType": self.answer_type,
            "normalizedStudent": self.normalized_student,
            "normalizedExpected": self.normalized_expected,
            "details": self.details,
        }


class InvalidMathInputError(ValueError):
    """Raised when student input has malformed syntax or forbidden tokens."""


# --- Security & parsing configuration ---

_FORBIDDEN_TOKENS_RE = re.compile(
    r"(__|"
    r"\b(?:import|exec|eval|open|compile|globals|locals|vars|dir|"
    r"getattr|setattr|delattr|lambda|def|class|return|yield|raise|"
    r"try|except|finally|with|for|while|if|else|elif|assert|print|"
    r"os|sys|subprocess|builtins|chr|ord|type|object|input|breakpoint|"
    r"help|memoryview|bytearray|bytes|format|evalf)\b|"
    r"\.\s*[A-Za-z_]|"
    r"['\"`;$@~&|:#])",
    re.IGNORECASE,
)

_VIETNAMESE_DIACRITICS_RE = re.compile(
    r"[ăâđêôơưĂÂĐÊÔƠƯáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ]"
)

_TRANSFORMATIONS = standard_transformations + (
    implicit_multiplication_application,
    convert_xor,
)

_SAFE_FUNCTIONS: dict[str, Any] = {
    "sqrt": sp.sqrt,
    "abs": sp.Abs,
    "Abs": sp.Abs,
    "sin": sp.sin,
    "cos": sp.cos,
    "tan": sp.tan,
    "cot": sp.cot,
    "sec": sp.sec,
    "csc": sp.csc,
    "asin": sp.asin,
    "acos": sp.acos,
    "atan": sp.atan,
    "arcsin": sp.asin,
    "arccos": sp.acos,
    "arctan": sp.atan,
    "sinh": sp.sinh,
    "cosh": sp.cosh,
    "tanh": sp.tanh,
    "log": sp.log,
    "ln": sp.log,
    "log10": lambda x: sp.log(x, 10),
    "log2": lambda x: sp.log(x, 2),
    "exp": sp.exp,
    "floor": sp.floor,
    "ceiling": sp.ceiling,
    "ceil": sp.ceiling,
    "factorial": sp.factorial,
    "gcd": sp.gcd,
    "lcm": sp.lcm,
}

_SAFE_CONSTANTS: dict[str, Any] = {
    "pi": sp.pi,
    "E": sp.E,
    "e": sp.E,
    "oo": sp.oo,
    "inf": sp.oo,
    "I": sp.I,
}

_SAFE_GLOBALS: dict[str, Any] = {
    "__builtins__": {},
    "Integer": sp.Integer,
    "Float": sp.Float,
    "Rational": sp.Rational,
    "Symbol": sp.Symbol,
    "Function": sp.Function,
    "factorial": sp.factorial,
    "Tuple": sp.Tuple,
}

_UREG = pint.UnitRegistry()

# Units recognized strictly in auto-detection to avoid treating algebraic
# variables like x, y, t, a as physical units.
_COMMON_SINGLE_LETTER_UNITS = {
    "m", "s", "g", "N", "J", "W", "V", "A", "K", "C", "F", "H", "T", "L", "h",
}
_QUANTITY_RE = re.compile(
    r"^\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?)\s+"
    r"([A-Za-zµ°Ω%][A-Za-z0-9_*/^().\-\sµ°Ω%]*)\s*$"
)
_REAL_SAMPLE_POINTS = (-3.71, -2.13, -0.73, 0.41, 1.37, 2.53, 4.19)
_POSITIVE_SAMPLE_POINTS = (0.41, 1.37, 2.53, 4.19)
_NEGATIVE_SAMPLE_POINTS = (-3.71, -2.13, -0.73)


# --- Input sanitization & preprocessing ---

def _validate_raw_input(text: str, *, allow_backslash: bool = False) -> str:
    if not isinstance(text, str):
        raise InvalidMathInputError("Dữ liệu nhập vào phải là chuỗi ký tự.")
    cleaned = text.strip()
    if not cleaned:
        raise InvalidMathInputError("Biểu thức rỗng.")
    if len(cleaned) > MAX_INPUT_LENGTH:
        raise InvalidMathInputError(f"Biểu thức quá dài (tối đa {MAX_INPUT_LENGTH} ký tự).")
    if "\n" in cleaned or "\r" in cleaned:
        raise InvalidMathInputError("Không được chứa ký tự xuống dòng.")
    if not allow_backslash and "\\" in cleaned:
        raise InvalidMathInputError("Không hỗ trợ ký tự '\\' không hợp lệ.")
    if _FORBIDDEN_TOKENS_RE.search(cleaned):
        raise InvalidMathInputError("Biểu thức chứa cú pháp hoặc từ khóa không được phép.")
    return cleaned


def _normalize_unicode_math(text: str) -> str:
    replacements = (
        ("−", "-"),
        ("–", "-"),
        ("×", "*"),
        ("·", "*"),
        ("÷", "/"),
        ("π", "pi"),
        ("∞", "oo"),
        ("≤", "<="),
        ("≥", ">="),
        ("²", "^2"),
        ("³", "^3"),
    )
    out = text
    for old, new in replacements:
        out = out.replace(old, new)
    out = re.sub(r"√\s*\(([^()]+)\)", r"sqrt(\1)", out)
    out = re.sub(r"√\s*([A-Za-z0-9_]+)", r"sqrt(\1)", out)
    return out


def _check_balanced_delimiters(text: str) -> None:
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    for ch in text:
        if ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if not stack or stack[-1] != pairs[ch]:
                raise InvalidMathInputError(f"Dấu ngoặc không cân bằng gần '{ch}'.")
            stack.pop()
    if stack:
        raise InvalidMathInputError("Dấu ngoặc chưa được đóng đầy đủ.")


def _split_top_level(text: str, sep: str = ",") -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    for idx, ch in enumerate(text):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth < 0:
                raise InvalidMathInputError("Dấu ngoặc không cân bằng.")
        elif ch == sep and depth == 0:
            parts.append(text[start:idx].strip())
            start = idx + 1
    if depth != 0:
        raise InvalidMathInputError("Dấu ngoặc chưa được đóng đầy đủ.")
    parts.append(text[start:].strip())
    return parts


def _build_local_dict(text: str) -> dict[str, Any]:
    local_dict: dict[str, Any] = {}
    local_dict.update(_SAFE_FUNCTIONS)
    local_dict.update(_SAFE_CONSTANTS)
    has_imaginary = bool(re.search(r"\bI\b", text))
    symbol_names = set(re.findall(r"\b[A-Za-z][A-Za-z0-9_]*\b", text))
    for name in symbol_names:
        if name not in local_dict:
            if has_imaginary:
                local_dict[name] = sp.Symbol(name)
            else:
                local_dict[name] = sp.Symbol(name, real=True)
    return local_dict


def _safe_parse_expr(raw: str) -> sp.Expr:
    text = _normalize_unicode_math(_validate_raw_input(raw))
    _check_balanced_delimiters(text)
    if re.search(r"([+\-*/^]\s*[*/^]|[+\-*/^]\s*$)", text):
        raise InvalidMathInputError(f"Cú pháp toán học không hợp lệ: '{raw}'.")
    if re.search(r"^[*/^]", text):
        raise InvalidMathInputError(f"Biểu thức bắt đầu bằng toán tử không hợp lệ: '{raw}'.")
    if any(ch in text for ch in ("=", "{", "}", "[", "]")):
        raise InvalidMathInputError(f"Biểu thức chứa ký tự không phù hợp: '{raw}'.")
    # Reject empty parens or trailing/leading garbage like "()"
    if "()" in text.replace(" ", ""):
        raise InvalidMathInputError("Không được để cặp ngoặc rỗng '()'.")

    local_dict = _build_local_dict(text)
    try:
        expr = parse_expr(
            text,
            local_dict=local_dict,
            global_dict=_SAFE_GLOBALS,
            transformations=_TRANSFORMATIONS,
            evaluate=True,
        )
    except Exception as exc:
        raise InvalidMathInputError(f"Không thể phân tích cú pháp '{raw}': {exc}") from exc

    if not isinstance(expr, sp.Basic):
        raise InvalidMathInputError(f"Kết quả phân tích không phải biểu thức toán học hợp lệ: '{raw}'.")
    return expr


# --- Answer type detection ---

def _looks_like_free_text(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    if _VIETNAMESE_DIACRITICS_RE.search(stripped):
        return True
    words = stripped.split()
    return len(words) >= 3 and not re.search(r"[=+\-*/^(){}\[\]]", stripped)


def _try_parse_quantity(raw: str) -> pint.Quantity | None:
    try:
        text = _normalize_unicode_math(_validate_raw_input(raw))
    except InvalidMathInputError:
        return None
    match = _QUANTITY_RE.match(text)
    if not match:
        return None
    num_part, unit_part = match.group(1), match.group(2).strip()
    # Reject obviously algebraic single letters that aren't common SI units
    if re.fullmatch(r"[A-Za-z]", unit_part) and unit_part not in _COMMON_SINGLE_LETTER_UNITS:
        return None
    # Normalize caret to ** for Pint
    unit_norm = unit_part.replace("^", "**")
    try:
        # Evaluate numeric part safely as rational/float
        if "/" in num_part:
            a, b = num_part.split("/", 1)
            val = float(a.strip()) / float(b.strip())
        else:
            val = float(num_part)
        unit = _UREG.parse_units(unit_norm)
        return _UREG.Quantity(val, unit)
    except (ValueError, TypeError, ZeroDivisionError, pint.PintError):
        return None


def _is_matrix_str(text: str) -> bool:
    s = text.strip()
    if s.startswith("Matrix(") and s.endswith(")"):
        s = s[len("Matrix("):-1].strip()
    return s.startswith("[[") and s.endswith("]]")


def _parse_matrix(raw: str) -> sp.Matrix:
    s = _normalize_unicode_math(_validate_raw_input(raw)).strip()
    if s.startswith("Matrix(") and s.endswith(")"):
        s = s[len("Matrix("):-1].strip()
    _check_balanced_delimiters(s)
    if not (s.startswith("[") and s.endswith("]")):
        raise InvalidMathInputError("Ma trận phải được bọc trong dấu ngoặc vuông [[...], [...]].")
    inner = s[1:-1].strip()
    row_strs = _split_top_level(inner, ",")
    rows: list[list[sp.Expr]] = []
    expected_cols: int | None = None
    for row_s in row_strs:
        rs = row_s.strip()
        if not (rs.startswith("[") and rs.endswith("]")):
            raise InvalidMathInputError("Mỗi hàng của ma trận phải được bọc trong dấu [...].")
        elem_strs = _split_top_level(rs[1:-1], ",")
        if expected_cols is None:
            expected_cols = len(elem_strs)
        elif len(elem_strs) != expected_cols:
            raise InvalidMathInputError("Các hàng của ma trận có số phần tử không đều nhau.")
        rows.append([_safe_parse_expr(e) for e in elem_strs])
    return sp.Matrix(rows)


def _is_set_str(text: str) -> bool:
    s = text.strip()
    return s.startswith("{") and s.endswith("}")


def _parse_set(raw: str) -> list[sp.Expr]:
    s = _normalize_unicode_math(_validate_raw_input(raw)).strip()
    _check_balanced_delimiters(s)
    if not (s.startswith("{") and s.endswith("}")):
        raise InvalidMathInputError("Tập hợp phải được bọc trong dấu ngoặc nhọn {...}.")
    inner = s[1:-1].strip()
    if not inner:
        return []
    parts = _split_top_level(inner, ",")
    return [_safe_parse_expr(p) for p in parts]


def _normalize_student_set(raw: str) -> str:
    _validate_raw_input(raw.replace(";", ","))
    text = raw.strip()
    if _is_set_str(text):
        inner = text[1:-1].strip()
        if ";" not in inner:
            return text
    else:
        inner = text
    inner = re.sub(r"\s+(?:hoặc|hoac|và|va)\s+", ";", inner, flags=re.IGNORECASE)
    if ";" in inner:
        parts = _split_top_level(inner, ";")
    else:
        if re.fullmatch(r"[+\-−]?\d+,\d+", inner):
            raise InvalidMathInputError("Dấu phẩy có thể là dấu thập phân. Viết 2; 3 cho hai nghiệm hoặc {2, 3}.")
        parts = _split_top_level(inner, ",")
    values = []
    for part in parts:
        value = re.sub(r"^[A-Za-z]\w*\s*=\s*", "", part)
        if re.fullmatch(r"[+\-−]?\d+,\d+", value):
            value = value.replace(",", ".")
        values.append(value)
    return "{" + ", ".join(values) + "}"


def _is_vector_str(text: str) -> bool:
    s = text.strip()
    if _is_matrix_str(s):
        return False
    if s.startswith("[") and s.endswith("]"):
        return True
    if s.startswith("(") and s.endswith(")"):
        try:
            parts = _split_top_level(s[1:-1], ",")
            return len(parts) >= 2
        except InvalidMathInputError:
            return False
    return False


def _parse_vector(raw: str) -> list[sp.Expr]:
    s = _normalize_unicode_math(_validate_raw_input(raw)).strip()
    _check_balanced_delimiters(s)
    if not ((s.startswith("(") and s.endswith(")")) or (s.startswith("[") and s.endswith("]"))):
        raise InvalidMathInputError("Vector phải được bọc trong (...) hoặc [...].")
    inner = s[1:-1].strip()
    if not inner:
        return []
    parts = _split_top_level(inner, ",")
    return [_safe_parse_expr(p) for p in parts]


def _is_equation_str(text: str) -> bool:
    s = text.strip()
    if any(op in s for op in ("==", "<=", ">=", "!=")):
        return False
    return s.count("=") == 1


def _parse_equation(raw: str) -> tuple[sp.Expr, sp.Expr]:
    s = _normalize_unicode_math(_validate_raw_input(raw)).strip()
    if s.count("=") != 1:
        raise InvalidMathInputError("Phương trình phải chứa đúng một dấu '='.")
    lhs_s, rhs_s = s.split("=", 1)
    if not lhs_s.strip() or not rhs_s.strip():
        raise InvalidMathInputError("Hai vế phương trình không được để trống.")
    return _safe_parse_expr(lhs_s), _safe_parse_expr(rhs_s)


def detect_answer_type(expected: str) -> str:
    s = expected.strip()
    if _looks_like_free_text(s):
        return "free_text"
    if _is_equation_str(s):
        return "equation"
    if _is_matrix_str(s):
        return "matrix"
    if _is_set_str(s):
        return "set"
    if _is_vector_str(s):
        return "vector"
    if _try_parse_quantity(s) is not None:
        return "quantity"
    try:
        expr = _safe_parse_expr(s)
        if not expr.free_symbols:
            return "number"
        return "expression"
    except InvalidMathInputError:
        return "free_text"


# --- Equivalence helpers ---

def _to_complex(expr: sp.Expr) -> complex | None:
    try:
        val = sp.N(expr, 30)
        if val.is_infinite or val is sp.nan or val.has(sp.nan, sp.zoo, sp.oo, -sp.oo):
            return None
        return complex(val)
    except (*_SYMPY_EVAL_ERRORS, AttributeError):
        return None


def _numeric_close(a: complex, b: complex, abs_tol: float, rel_tol: float) -> bool:
    return cmath.isclose(a, b, rel_tol=rel_tol, abs_tol=abs_tol)


def _compare_numeric_sampling(
    e_exp: sp.Expr,
    e_stu: sp.Expr,
    symbols: list[sp.Symbol],
    abs_tol: float,
    rel_tol: float,
) -> tuple[bool, bool, bool]:
    """Compare two expressions numerically across negative and positive real samples.

    Returns ``(all_valid_match, pos_only_match, had_valid_samples)``.
    """
    pos_matches: list[bool] = []
    neg_matches: list[bool] = []

    if len(symbols) == 1:
        sym = symbols[0]
        for pt in _REAL_SAMPLE_POINTS:
            v_exp = _to_complex(e_exp.subs(sym, sp.Float(pt)))
            v_stu = _to_complex(e_stu.subs(sym, sp.Float(pt)))
            if v_exp is None or v_stu is None:
                continue
            ok = _numeric_close(v_exp, v_stu, abs_tol, rel_tol)
            if pt > 0:
                pos_matches.append(ok)
            else:
                neg_matches.append(ok)
    else:
        for idx, _ in enumerate(_REAL_SAMPLE_POINTS):
            subs_pos = {s: sp.Float(_POSITIVE_SAMPLE_POINTS[(idx + j) % len(_POSITIVE_SAMPLE_POINTS)]) for j, s in enumerate(symbols)}
            v_exp = _to_complex(e_exp.subs(subs_pos))
            v_stu = _to_complex(e_stu.subs(subs_pos))
            if v_exp is not None and v_stu is not None:
                pos_matches.append(_numeric_close(v_exp, v_stu, abs_tol, rel_tol))

            subs_neg = {
                s: sp.Float(_REAL_SAMPLE_POINTS[(idx + 2 * j) % len(_REAL_SAMPLE_POINTS)])
                for j, s in enumerate(symbols)
            }
            v_exp_n = _to_complex(e_exp.subs(subs_neg))
            v_stu_n = _to_complex(e_stu.subs(subs_neg))
            if v_exp_n is not None and v_stu_n is not None:
                neg_matches.append(_numeric_close(v_exp_n, v_stu_n, abs_tol, rel_tol))

    all_checks = pos_matches + neg_matches
    if not all_checks:
        return False, False, False
    all_match = all(all_checks)
    pos_only = bool(pos_matches) and all(pos_matches) and bool(neg_matches) and not all(neg_matches)
    return all_match, pos_only, True


def _expressions_equivalent(
    e_exp: sp.Expr,
    e_stu: sp.Expr,
    *,
    abs_tol: float,
    rel_tol: float,
) -> tuple[bool, dict[str, Any]]:
    """Determine if two SymPy expressions are mathematically equivalent."""
    symbols = sorted(e_exp.free_symbols | e_stu.free_symbols, key=lambda s: s.name)
    diff = e_exp - e_stu

    # Pure numeric expressions
    if not symbols:
        try:
            simp = sp.simplify(diff)
            if simp == 0:
                return True, {"method": "symbolic_exact"}
        except _SYMPY_EVAL_ERRORS as exc:
            _LOGGER.debug("Numeric symbolic simplification skipped: %s", exc)
        c_exp = _to_complex(e_exp)
        c_stu = _to_complex(e_stu)
        if c_exp is not None and c_stu is not None:
            ok = _numeric_close(c_exp, c_stu, abs_tol, rel_tol)
            return ok, {
                "method": "numeric_tolerance",
                "absTol": abs_tol,
                "relTol": rel_tol,
                "absDiff": abs(c_exp - c_stu),
            }
        return False, {"method": "numeric_inconclusive"}

    # Symbolic simplification (real assumptions preserved in symbols)
    try:
        expanded = sp.expand(diff)
        if expanded == 0:
            return True, {"method": "symbolic_expand"}
        simp = sp.simplify(diff)
        if simp == 0:
            return True, {"method": "symbolic_simplify"}
        if simp.has(sp.sin, sp.cos, sp.tan, sp.cot) and sp.trigsimp(diff) == 0:
            return True, {"method": "symbolic_trigsimp"}
    except _SYMPY_EVAL_ERRORS as exc:
        _LOGGER.debug("Symbolic equivalence check fell back to numeric sampling: %s", exc)

    # Always run numeric sampling when symbolic is not zero to catch
    # domain-sensitive differences (e.g., sqrt(x^2) vs x) or inconclusive simplify.
    all_match, pos_only, had_samples = _compare_numeric_sampling(
        e_exp, e_stu, symbols, abs_tol, rel_tol
    )
    if all_match and had_samples:
        return True, {"method": "numeric_sampling", "absTol": abs_tol, "relTol": rel_tol}
    return False, {
        "method": "domain_sensitive" if pos_only else "symbolic_and_numeric_mismatch",
        "matchesOnlyOnPositiveDomain": pos_only,
    }


def _equations_equivalent(
    exp_eq: tuple[sp.Expr, sp.Expr],
    stu_eq: tuple[sp.Expr, sp.Expr],
    *,
    abs_tol: float,
    rel_tol: float,
) -> tuple[bool, dict[str, Any]]:
    f_exp = sp.expand(exp_eq[0] - exp_eq[1])
    f_stu = sp.expand(stu_eq[0] - stu_eq[1])

    exp_zero = sp.simplify(f_exp) == 0
    stu_zero = sp.simplify(f_stu) == 0
    if exp_zero and stu_zero:
        return True, {"method": "trivial_identity"}
    if exp_zero != stu_zero:
        return False, {"method": "identity_mismatch"}

    # Exact ratio check: f_exp = c * f_stu for a nonzero constant c
    try:
        ratio = sp.simplify(f_exp / f_stu)
        if not ratio.free_symbols and ratio != 0 and ratio.is_finite is not False:
            return True, {"method": "equation_constant_ratio", "scaleFactor": str(ratio)}
    except _SYMPY_EVAL_ERRORS as exc:
        _LOGGER.debug("Symbolic equation ratio check skipped: %s", exc)

    # Numeric constant-ratio check across sample points (for transcendental equations)
    symbols = sorted(f_exp.free_symbols | f_stu.free_symbols, key=lambda s: s.name)
    if not symbols:
        return False, {"method": "equation_numeric_mismatch"}

    ratios: list[complex] = []
    for idx, pt in enumerate(_REAL_SAMPLE_POINTS):
        subs = {s: sp.Float(_REAL_SAMPLE_POINTS[(idx + j) % len(_REAL_SAMPLE_POINTS)]) for j, s in enumerate(symbols)}
        ve = _to_complex(f_exp.subs(subs))
        vs = _to_complex(f_stu.subs(subs))
        if ve is None or vs is None:
            continue
        if abs(vs) < 1e-12:
            if abs(ve) > abs_tol:
                return False, {"method": "equation_root_mismatch"}
            continue
        ratios.append(ve / vs)

    if len(ratios) >= 2:
        ref = ratios[0]
        if abs(ref) > 1e-12 and all(_numeric_close(ref, r, abs_tol, rel_tol) for r in ratios[1:]):
            return True, {"method": "equation_sampled_ratio", "scaleFactor": str(round(ref.real, 6))}

    return False, {"method": "equation_not_equivalent"}


# --- Core verification entry point ---

def verify_answer(
    expected: str,
    student: str,
    *,
    answer_type: str | None = None,
    abs_tol: float = DEFAULT_ABS_TOL,
    rel_tol: float = DEFAULT_REL_TOL,
) -> VerificationResult:
    """Verify a student's answer against the expected answer without using eval/exec."""
    expected_str = str(expected or "").strip()
    student_str = str(student or "").strip()

    if not expected_str:
        return VerificationResult(
            verdict=Verdict.UNVERIFIABLE,
            is_correct=False,
            explanation="Chưa có đáp án chuẩn để kiểm chứng tự động.",
            answer_type="free_text",
            normalized_student=student_str,
            normalized_expected="",
        )

    detected_type = answer_type or detect_answer_type(expected_str)

    if detected_type == "free_text":
        return VerificationResult(
            verdict=Verdict.UNVERIFIABLE,
            is_correct=False,
            explanation="Đáp án dạng mô tả tự luận nên chưa thể kiểm chứng tự động. Vui lòng nhờ giáo viên AI đánh giá.",
            answer_type="free_text",
            normalized_student=student_str,
            normalized_expected=expected_str,
        )

    if not student_str:
        return VerificationResult(
            verdict=Verdict.INVALID_INPUT,
            is_correct=False,
            explanation="Bạn chưa nhập đáp án.",
            answer_type=detected_type,
            normalized_student="",
            normalized_expected=expected_str,
        )

    try:
        if detected_type in ("number", "quantity"):
            student_str = re.sub(r"(?<=\d),(?=\d+(?:\s|$))", ".", student_str, count=1)
        if detected_type == "quantity":
            return _verify_quantity(expected_str, student_str, abs_tol, rel_tol)
        if detected_type == "equation":
            return _verify_equation(expected_str, student_str, abs_tol, rel_tol)
        if detected_type == "matrix":
            return _verify_matrix(expected_str, student_str, abs_tol, rel_tol)
        if detected_type == "set":
            return _verify_set(expected_str, _normalize_student_set(student_str), abs_tol, rel_tol)
        if detected_type == "vector":
            return _verify_vector(expected_str, student_str, abs_tol, rel_tol)
        return _verify_expr_or_number(expected_str, student_str, detected_type, abs_tol, rel_tol)
    except InvalidMathInputError as exc:
        return VerificationResult(
            verdict=Verdict.INVALID_INPUT,
            is_correct=False,
            explanation=f"Cú pháp đáp án chưa hợp lệ: {exc}",
            answer_type=detected_type,
            normalized_student=student_str,
            normalized_expected=expected_str,
            details={"reason": str(exc)},
        )
    except _VERIFY_RUNTIME_ERRORS as exc:
        return VerificationResult(
            verdict=Verdict.VERIFICATION_ERROR,
            is_correct=False,
            explanation="Hệ thống kiểm chứng gặp lỗi nội bộ nên chưa chấm điểm đáp án này.",
            answer_type=detected_type,
            normalized_student=student_str,
            normalized_expected=expected_str,
            details={"error": type(exc).__name__, "message": str(exc)},
        )


def _verify_quantity(expected_str: str, student_str: str, abs_tol: float, rel_tol: float) -> VerificationResult:
    _validate_raw_input(student_str)
    q_exp = _try_parse_quantity(expected_str)
    if q_exp is None:
        return VerificationResult(
            verdict=Verdict.UNVERIFIABLE,
            is_correct=False,
            explanation="Không thể phân tích đơn vị vật lý của đáp án chuẩn.",
            answer_type="quantity",
            normalized_student=student_str,
            normalized_expected=expected_str,
        )
    q_stu = _try_parse_quantity(student_str)
    if q_stu is None:
        raise InvalidMathInputError(
            "Không nhận diện được đại lượng vật lý và đơn vị (ví dụ hợp lệ: '10 m/s', '100 cm')."
        )
    if not q_exp.is_compatible_with(q_stu):
        return VerificationResult(
            verdict=Verdict.INCORRECT,
            is_correct=False,
            explanation=(
                f"Đơn vị không tương thích: bạn nhập đơn vị '{q_stu.units}', "
                f"trong khi đáp án chuẩn có đơn vị '{q_exp.units}'."
            ),
            answer_type="quantity",
            normalized_student=str(q_stu),
            normalized_expected=str(q_exp),
            details={"unitMismatch": True},
        )
    q_stu_conv = q_stu.to(q_exp.units)
    is_ok = math.isclose(float(q_stu_conv.magnitude), float(q_exp.magnitude), rel_tol=rel_tol, abs_tol=abs_tol)
    return VerificationResult(
        verdict=Verdict.CORRECT if is_ok else Verdict.INCORRECT,
        is_correct=is_ok,
        explanation=(
            "Chính xác! Giá trị và đơn vị vật lý tương đương với đáp án chuẩn."
            if is_ok
            else f"Chưa chính xác. Sau khi quy đổi về '{q_exp.units}', giá trị của bạn là {q_stu_conv.magnitude:g}."
        ),
        answer_type="quantity",
        normalized_student=str(q_stu_conv),
        normalized_expected=str(q_exp),
        details={"convertedStudent": str(q_stu_conv), "absTol": abs_tol, "relTol": rel_tol},
    )


def _verify_equation(expected_str: str, student_str: str, abs_tol: float, rel_tol: float) -> VerificationResult:
    exp_eq = _parse_equation(expected_str)
    stu_eq = _parse_equation(student_str)
    is_ok, details = _equations_equivalent(exp_eq, stu_eq, abs_tol=abs_tol, rel_tol=rel_tol)
    return VerificationResult(
        verdict=Verdict.CORRECT if is_ok else Verdict.INCORRECT,
        is_correct=is_ok,
        explanation=(
            "Chính xác! Phương trình bạn nhập tương đương với đáp án chuẩn."
            if is_ok
            else "Chưa chính xác. Phương trình bạn nhập chưa tương đương với đáp án chuẩn."
        ),
        answer_type="equation",
        normalized_student=f"{stu_eq[0]} = {stu_eq[1]}",
        normalized_expected=f"{exp_eq[0]} = {exp_eq[1]}",
        details=details,
    )


def _verify_matrix(expected_str: str, student_str: str, abs_tol: float, rel_tol: float) -> VerificationResult:
    m_exp = _parse_matrix(expected_str)
    m_stu = _parse_matrix(student_str)
    if m_exp.shape != m_stu.shape:
        return VerificationResult(
            verdict=Verdict.INCORRECT,
            is_correct=False,
            explanation=f"Kích thước ma trận không khớp: bạn nhập {m_stu.shape[0]}x{m_stu.shape[1]}, cần {m_exp.shape[0]}x{m_exp.shape[1]}.",
            answer_type="matrix",
            normalized_student=str(m_stu.tolist()),
            normalized_expected=str(m_exp.tolist()),
            details={"expectedShape": list(m_exp.shape), "studentShape": list(m_stu.shape)},
        )
    all_ok = True
    mismatches: list[list[int]] = []
    for r in range(m_exp.rows):
        for c in range(m_exp.cols):
            ok, _ = _expressions_equivalent(m_exp[r, c], m_stu[r, c], abs_tol=abs_tol, rel_tol=rel_tol)
            if not ok:
                all_ok = False
                mismatches.append([r, c])
    return VerificationResult(
        verdict=Verdict.CORRECT if all_ok else Verdict.INCORRECT,
        is_correct=all_ok,
        explanation=(
            "Chính xác! Ma trận khớp hoàn toàn với đáp án chuẩn."
            if all_ok
            else f"Chưa chính xác ở {len(mismatches)} vị trí phần tử trong ma trận."
        ),
        answer_type="matrix",
        normalized_student=str(m_stu.tolist()),
        normalized_expected=str(m_exp.tolist()),
        details={"mismatches": mismatches},
    )


def _verify_set(expected_str: str, student_str: str, abs_tol: float, rel_tol: float) -> VerificationResult:
    exp_items = _parse_set(expected_str)
    stu_items = _parse_set(student_str)

    matched_exp: set[int] = set()
    matched_stu: set[int] = set()
    for si, s_expr in enumerate(stu_items):
        for ei, e_expr in enumerate(exp_items):
            if ei in matched_exp:
                continue
            ok, _ = _expressions_equivalent(e_expr, s_expr, abs_tol=abs_tol, rel_tol=rel_tol)
            if ok:
                matched_exp.add(ei)
                matched_stu.add(si)
                break

    missing_count = len(exp_items) - len(matched_exp)
    extra_count = len(stu_items) - len(matched_stu)

    if missing_count == 0 and extra_count == 0:
        verdict = Verdict.CORRECT
        is_correct = True
        explanation = "Chính xác! Tập hợp bạn nhập trùng khớp với đáp án chuẩn."
    elif len(matched_exp) > 0:
        verdict = Verdict.PARTIALLY_CORRECT
        is_correct = False
        parts = []
        if missing_count:
            parts.append(f"thiếu {missing_count} phần tử")
        if extra_count:
            parts.append(f"dư {extra_count} phần tử không khớp")
        explanation = f"Đúng một phần ({len(matched_exp)}/{len(exp_items)} phần tử chuẩn; {', '.join(parts)})."
    else:
        verdict = Verdict.INCORRECT
        is_correct = False
        explanation = "Chưa chính xác. Các phần tử trong tập hợp chưa khớp với đáp án chuẩn."

    return VerificationResult(
        verdict=verdict,
        is_correct=is_correct,
        explanation=explanation,
        answer_type="set",
        normalized_student="{" + ", ".join(str(x) for x in stu_items) + "}",
        normalized_expected="{" + ", ".join(str(x) for x in exp_items) + "}",
        details={
            "matchedCount": len(matched_exp),
            "expectedCount": len(exp_items),
            "missingCount": missing_count,
            "extraCount": extra_count,
        },
    )


def _verify_vector(expected_str: str, student_str: str, abs_tol: float, rel_tol: float) -> VerificationResult:
    v_exp = _parse_vector(expected_str)
    v_stu = _parse_vector(student_str)
    if len(v_exp) != len(v_stu):
        return VerificationResult(
            verdict=Verdict.INCORRECT,
            is_correct=False,
            explanation=f"Số chiều vector không khớp: bạn nhập {len(v_stu)}, cần {len(v_exp)}.",
            answer_type="vector",
            normalized_student="(" + ", ".join(str(x) for x in v_stu) + ")",
            normalized_expected="(" + ", ".join(str(x) for x in v_exp) + ")",
        )
    all_ok = True
    mismatches: list[int] = []
    for idx, (e_elem, s_elem) in enumerate(zip(v_exp, v_stu, strict=True)):
        ok, _ = _expressions_equivalent(e_elem, s_elem, abs_tol=abs_tol, rel_tol=rel_tol)
        if not ok:
            all_ok = False
            mismatches.append(idx)
    return VerificationResult(
        verdict=Verdict.CORRECT if all_ok else Verdict.INCORRECT,
        is_correct=all_ok,
        explanation=(
            "Chính xác! Vector/bộ số khớp với đáp án chuẩn."
            if all_ok
            else f"Chưa chính xác ở thành phần thứ {[i + 1 for i in mismatches]} của vector."
        ),
        answer_type="vector",
        normalized_student="(" + ", ".join(str(x) for x in v_stu) + ")",
        normalized_expected="(" + ", ".join(str(x) for x in v_exp) + ")",
        details={"mismatches": mismatches},
    )


def _verify_expr_or_number(
    expected_str: str,
    student_str: str,
    detected_type: str,
    abs_tol: float,
    rel_tol: float,
) -> VerificationResult:
    e_exp = _safe_parse_expr(expected_str)
    e_stu = _safe_parse_expr(student_str)
    is_ok, details = _expressions_equivalent(e_exp, e_stu, abs_tol=abs_tol, rel_tol=rel_tol)
    if is_ok:
        explanation = "Chính xác! Kết quả tương đương với đáp án chuẩn."
    elif details.get("matchesOnlyOnPositiveDomain"):
        explanation = (
            "Chưa chính xác trên toàn miền số thực. Biểu thức chỉ khớp với giá trị dương "
            "(lưu ý điều kiện xác định và dấu giá trị tuyệt đối, ví dụ sqrt(x²) = |x|)."
        )
    else:
        explanation = "Chưa khớp với đáp án chuẩn. Hãy kiểm tra lại dấu, hệ số hoặc bước biến đổi."
    return VerificationResult(
        verdict=Verdict.CORRECT if is_ok else Verdict.INCORRECT,
        is_correct=is_ok,
        explanation=explanation,
        answer_type=detected_type,
        normalized_student=str(e_stu),
        normalized_expected=str(e_exp),
        details=details,
    )


async def verify_answer_async(
    expected: str,
    student: str,
    *,
    answer_type: str | None = None,
    abs_tol: float = DEFAULT_ABS_TOL,
    rel_tol: float = DEFAULT_REL_TOL,
    timeout_sec: float = DEFAULT_TIMEOUT_SEC,
) -> VerificationResult:
    """Run ``verify_answer`` in a worker thread with a strict timeout."""
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                verify_answer,
                expected,
                student,
                answer_type=answer_type,
                abs_tol=abs_tol,
                rel_tol=rel_tol,
            ),
            timeout=timeout_sec,
        )
    except TimeoutError:
        return VerificationResult(
            verdict=Verdict.VERIFICATION_ERROR,
            is_correct=False,
            explanation="Quá thời gian kiểm chứng tự động nên hệ thống chưa chấm điểm đáp án này.",
            answer_type=answer_type or "unknown",
            normalized_student=str(student or "").strip(),
            normalized_expected=str(expected or "").strip(),
            details={"error": "TimeoutError", "timeoutSec": timeout_sec},
        )
    except (*_VERIFY_RUNTIME_ERRORS, OSError) as exc:
        return VerificationResult(
            verdict=Verdict.VERIFICATION_ERROR,
            is_correct=False,
            explanation="Hệ thống kiểm chứng gặp lỗi nội bộ nên chưa chấm điểm đáp án này.",
            answer_type=answer_type or "unknown",
            normalized_student=str(student or "").strip(),
            normalized_expected=str(expected or "").strip(),
            details={"error": type(exc).__name__, "message": str(exc)},
        )
