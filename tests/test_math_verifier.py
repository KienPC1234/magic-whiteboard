"""Unit tests for whiteboard.math_verifier."""

from __future__ import annotations

import asyncio

import pytest

from whiteboard.math_verifier import Verdict, verify_answer, verify_answer_async


def test_exact_fractions_and_decimals() -> None:
    res = verify_answer("0.5", "1/2")
    assert res.verdict is Verdict.CORRECT
    assert res.is_correct is True


@pytest.mark.parametrize("answer", ["2; 3", "x = 2 hoặc x = 3", "{2, 3}", "2 và 3"])
def test_vietnamese_short_root_answers(answer: str) -> None:
    assert verify_answer("{2, 3}", answer).verdict is Verdict.CORRECT


def test_decimal_comma_depends_on_expected_type() -> None:
    assert verify_answer("2.3", "2,3").verdict is Verdict.CORRECT
    assert verify_answer("1.5 m", "1,5 m").verdict is Verdict.CORRECT
    assert verify_answer("{1.5, 2.5}", "1,5; 2,5").verdict is Verdict.CORRECT
    ambiguous = verify_answer("{2, 3}", "2,3")
    assert ambiguous.verdict is Verdict.INVALID_INPUT
    assert "Dấu phẩy" in ambiguous.explanation


def test_exact_radical() -> None:
    res = verify_answer("2", "sqrt(4)")
    assert res.verdict is Verdict.CORRECT
    assert res.is_correct is True


def test_algebraic_equivalence() -> None:
    res = verify_answer("x^2 + 2*x + 1", "(x+1)^2")
    assert res.verdict is Verdict.CORRECT
    assert res.is_correct is True


def test_trig_identity() -> None:
    res = verify_answer("1", "sin(x)^2 + cos(x)^2")
    assert res.verdict is Verdict.CORRECT
    assert res.is_correct is True


def test_quantity_cm_vs_m() -> None:
    res = verify_answer("1 m", "100 cm")
    assert res.verdict is Verdict.CORRECT
    assert res.is_correct is True
    assert res.answer_type == "quantity"


def test_quantity_kmh_vs_ms() -> None:
    res = verify_answer("10 m/s", "36 km/h")
    assert res.verdict is Verdict.CORRECT
    assert res.is_correct is True
    assert res.answer_type == "quantity"


def test_quantity_unit_mismatch() -> None:
    res = verify_answer("10 m/s", "10 m")
    assert res.verdict is Verdict.INCORRECT
    assert res.is_correct is False
    assert res.details.get("unitMismatch") is True


def test_set_order_independent() -> None:
    res = verify_answer("{y, x}", "{x, y}")
    assert res.verdict is Verdict.CORRECT
    assert res.is_correct is True
    assert res.answer_type == "set"


def test_set_partially_correct() -> None:
    res = verify_answer("{1, 2}", "{1}")
    assert res.verdict is Verdict.PARTIALLY_CORRECT
    assert res.is_correct is False
    assert res.details["matchedCount"] == 1
    assert res.details["missingCount"] == 1


def test_equivalent_equations() -> None:
    res = verify_answer("x = -2", "2*x + 4 = 0")
    assert res.verdict is Verdict.CORRECT
    assert res.is_correct is True
    assert res.answer_type == "equation"


def test_equivalent_linear_equations_two_vars() -> None:
    res = verify_answer("x - y + 1 = 0", "y = x + 1")
    assert res.verdict is Verdict.CORRECT
    assert res.is_correct is True


def test_non_equivalent_equations() -> None:
    res = verify_answer("x = 3", "x = 2")
    assert res.verdict is Verdict.INCORRECT
    assert res.is_correct is False


def test_equivalent_matrices() -> None:
    res = verify_answer("Matrix([[1, 2], [3, 4]])", "[[1, 2], [3, 4]]")
    assert res.verdict is Verdict.CORRECT
    assert res.is_correct is True
    assert res.answer_type == "matrix"


def test_matrix_shape_mismatch() -> None:
    res = verify_answer("[[1, 2], [3, 4]]", "[[1, 2, 3], [4, 5, 6]]")
    assert res.verdict is Verdict.INCORRECT
    assert res.is_correct is False


def test_vector_equivalence() -> None:
    res = verify_answer("(1, 2)", "[1.0, 2.0]")
    assert res.verdict is Verdict.CORRECT
    assert res.is_correct is True
    assert res.answer_type == "vector"


def test_approximate_numerical_tolerance() -> None:
    loose = verify_answer("pi", "3.14159", abs_tol=1e-4)
    assert loose.verdict is Verdict.CORRECT
    assert loose.is_correct is True

    tight = verify_answer("pi", "3.14159", abs_tol=1e-8, rel_tol=1e-8)
    assert tight.verdict is Verdict.INCORRECT
    assert tight.is_correct is False


@pytest.mark.parametrize("bad_input", ["2 + * 3", "((x", "x +", "()"])
def test_invalid_syntax(bad_input: str) -> None:
    res = verify_answer("x + 1", bad_input)
    assert res.verdict is Verdict.INVALID_INPUT
    assert res.is_correct is False


def test_injection_attempt_blocked() -> None:
    res = verify_answer("0", "__import__('os').system('echo hi')")
    assert res.verdict is Verdict.INVALID_INPUT
    assert res.is_correct is False


def test_domain_sensitive_sqrt_x_squared() -> None:
    res = verify_answer("x", "sqrt(x^2)")
    assert res.verdict is not Verdict.CORRECT
    assert res.verdict is Verdict.INCORRECT
    assert res.details.get("matchesOnlyOnPositiveDomain") is True


def test_free_text_unverifiable() -> None:
    res = verify_answer("Hàm số đồng biến trên khoảng đã cho", "đồng biến")
    assert res.verdict is Verdict.UNVERIFIABLE
    assert res.is_correct is False


def test_verify_answer_async_ok() -> None:
    res = asyncio.run(verify_answer_async("(x + 1)^2", "x^2 + 2*x + 1"))
    assert res.verdict is Verdict.CORRECT
    assert res.is_correct is True


def test_verify_answer_async_timeout() -> None:
    res = asyncio.run(verify_answer_async("x^2 + 2*x + 1", "(x + 1)^2", timeout_sec=1e-9))
    assert res.verdict is Verdict.VERIFICATION_ERROR
    assert res.is_correct is False
