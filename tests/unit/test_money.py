"""Money parsing, formatting and allocation behaviour."""

from __future__ import annotations

import pytest

from bayline.errors import MoneyError
from bayline.money import (
    Rounding,
    basis_points_of,
    format_cents,
    format_usd,
    parse_cents,
    percent_of,
    whole_percent_of,
)


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("0", 0),
        ("0.00", 0),
        ("1", 100),
        ("1.5", 150),
        ("1.05", 105),
        ("1,234.56", 123456),
        (" 42.10 ", 4210),
        ("-7.25", -725),
        ("+7.25", 725),
        ("999,999,999.99", 99999999999),
    ],
)
def test_parse_cents_accepts_exact_decimal_amounts(text: str, cents: int) -> None:
    assert parse_cents(text) == cents


@pytest.mark.parametrize(
    "text",
    ["", "   ", "abc", "1.234", "1.", ".5", "1..2", "1,23.00", "12,34.00", "1 000", "--1", "-0"],
)
def test_parse_cents_refuses_malformed_amounts(text: str) -> None:
    with pytest.raises(MoneyError):
        parse_cents(text)


def test_parse_cents_refuses_fractional_cents_with_a_named_field() -> None:
    with pytest.raises(MoneyError) as raised:
        parse_cents("10.005", field="per_diem_rate")

    assert raised.value.code == "E_MONEY_INVALID"
    assert raised.value.details[0].field == "per_diem_rate"
    assert "fraction of a cent" in raised.value.details[0].reason


def test_parse_cents_can_forbid_negative_amounts() -> None:
    with pytest.raises(MoneyError):
        parse_cents("-1.00", allow_negative=False)


def test_parse_cents_refuses_values_beyond_the_supported_range() -> None:
    with pytest.raises(MoneyError):
        parse_cents("99999999999999.99")


@pytest.mark.parametrize(
    ("cents", "plain", "formatted"),
    [
        (0, "0.00", "$0.00"),
        (5, "0.05", "$0.05"),
        (123456, "1234.56", "$1,234.56"),
        (-123456, "-1234.56", "-$1,234.56"),
    ],
)
def test_formatting_round_trips(cents: int, plain: str, formatted: str) -> None:
    assert format_cents(cents) == plain
    assert format_usd(cents) == formatted
    assert parse_cents(plain) == cents


@pytest.mark.parametrize(
    ("cents", "basis_points", "rounding", "expected"),
    [
        (10000, 825, Rounding.HALF_UP, 825),
        (101, 500, Rounding.HALF_UP, 5),
        (101, 500, Rounding.DOWN, 5),
        (103, 500, Rounding.HALF_UP, 5),
        (103, 500, Rounding.UP, 6),
        (-103, 500, Rounding.UP, -6),
        (0, 2000, Rounding.HALF_UP, 0),
    ],
)
def test_percent_of_resolves_fractions_as_asked(
    cents: int, basis_points: int, rounding: Rounding, expected: int
) -> None:
    assert percent_of(cents, basis_points, rounding=rounding) == expected


def test_percent_of_refuses_negative_rates() -> None:
    with pytest.raises(MoneyError):
        percent_of(100, -1)


def test_basis_points_of_resolves_the_half_up() -> None:
    assert basis_points_of(1, 3) == 3333
    assert basis_points_of(1, 8) == 1250
    # 1 / 32 is exactly 312.5 basis points: half-up says 313, banker's says 312.
    assert basis_points_of(1, 32) == 313


def test_whole_percent_of_resolves_the_half_up() -> None:
    assert whole_percent_of(59, 60) == 98
    assert whole_percent_of(1, 8) == 13
    assert whole_percent_of(1, 2) == 50


def test_a_whole_of_zero_has_no_share_to_report() -> None:
    assert basis_points_of(30, 0) == 0
    assert whole_percent_of(30, 0) == 0


def test_a_share_refuses_a_negative_whole_and_non_integers() -> None:
    with pytest.raises(MoneyError):
        basis_points_of(1, -1)
    with pytest.raises(MoneyError):
        whole_percent_of(1.5, 2)  # type: ignore[arg-type]


def test_the_two_shares_agree_within_a_whole_percent() -> None:
    for part, whole in ((1, 3), (2, 3), (59, 60), (7, 9)):
        assert whole_percent_of(part, whole) == round(basis_points_of(part, whole) / 100)
