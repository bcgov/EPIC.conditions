"""Tests for condition number helpers (CR-235)."""

import pytest

from condition_api.utils.condition_number import (
    CONDITION_NUMBER_ERROR,
    condition_number_key,
    condition_number_sort_key,
    normalize_condition_number,
)


@pytest.mark.parametrize("raw, expected", [
    ("7", "7"),
    ("A7", "A7"),
    ("a7", "a7"),
    ("  A7  ", "A7"),
    ("7A", "7A"),
    (7, "7"),
    ("", None),
    ("   ", None),
    (None, None),
])
def test_normalize_condition_number_accepts_letters_and_numbers(raw, expected):
    """Letters and digits pass; surrounding spaces are trimmed; blank becomes None."""
    assert normalize_condition_number(raw) == expected


@pytest.mark.parametrize("raw", ["A-7", "7.1", "A 7", "7)", "#7", "A7!", "é7", True, 7.5])
def test_normalize_condition_number_rejects_anything_else(raw):
    """Anything that isn't letters and numbers is refused with the user-facing message."""
    with pytest.raises(ValueError) as exc:
        normalize_condition_number(raw)
    assert str(exc.value) == CONDITION_NUMBER_ERROR


def test_normalize_condition_number_rejects_overlong_values():
    """Values longer than the column are refused rather than failing in the database."""
    with pytest.raises(ValueError):
        normalize_condition_number("A" * 51)


def test_condition_number_key_is_case_insensitive():
    """A7 and a7 are the same number; 7 and A7 are not."""
    assert condition_number_key("A7") == condition_number_key("a7")
    assert condition_number_key("7") != condition_number_key("A7")
    assert condition_number_key(None) is None
    assert condition_number_key(7) == "7"


def test_condition_number_sort_key_orders_naturally():
    """Conditions sort as 1, 2, 7, 7A, 10, A1, A2, A10, B1 with blanks last."""
    shuffled = ["A10", "B1", None, "10", "a2", "7A", "1", "A1", "7", "2"]
    assert sorted(shuffled, key=condition_number_sort_key) == [
        "1", "2", "7", "7A", "10", "A1", "a2", "A10", "B1", None
    ]


def test_condition_number_sort_key_handles_legacy_integers():
    """Integers (old payloads) sort alongside their string forms."""
    assert sorted([10, "9", 2], key=condition_number_sort_key) == [2, "9", 10]
