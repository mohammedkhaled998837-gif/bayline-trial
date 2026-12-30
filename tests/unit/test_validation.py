"""Field validators: what they accept, normalise and refuse."""

from __future__ import annotations

import pytest

from bayline.domain.validation import (
    optional_text,
    require_choice,
    require_code,
    require_email,
    require_int,
    require_text,
    require_timezone,
)
from bayline.errors import ValidationError


def test_require_text_trims_and_keeps_inner_spacing() -> None:
    assert require_text("  North  Dock ", "name") == "North  Dock"


@pytest.mark.parametrize("value", ["", "   ", None, 5])
def test_require_text_refuses_blank_and_non_string_values(value: object) -> None:
    with pytest.raises(ValidationError):
        require_text(value, "name")


def test_require_text_refuses_overlong_values() -> None:
    with pytest.raises(ValidationError) as raised:
        require_text("x" * 81, "name", max_length=80)

    assert raised.value.details[0].field == "name"
    assert "at most 80 characters" in raised.value.details[0].reason


def test_require_code_uppercases_and_accepts_dashes() -> None:
    assert require_code(" dock-3 ") == "DOCK-3"


@pytest.mark.parametrize("value", ["1DOCK", "D", "DOCK_3", "DOCK 3", "DOCKS-TOO-LONG-CODE"])
def test_require_code_refuses_unusable_codes(value: str) -> None:
    with pytest.raises(ValidationError):
        require_code(value)


def test_require_int_refuses_bools_and_floats() -> None:
    assert require_int(5, "pieces", minimum=0) == 5
    for value in (True, 5.0, "5"):
        with pytest.raises(ValidationError):
            require_int(value, "pieces")


def test_require_int_enforces_bounds() -> None:
    with pytest.raises(ValidationError) as raised:
        require_int(10, "trailer_limit_ft", minimum=20, maximum=60)

    assert raised.value.details[0].reason == "must be at least 20"

    with pytest.raises(ValidationError) as raised:
        require_int(61, "trailer_limit_ft", minimum=20, maximum=60)

    assert raised.value.details[0].reason == "must be at most 60"


def test_require_choice_is_case_sensitive() -> None:
    assert require_choice("drop", "kind", ["drop", "live", "pickup"]) == "drop"

    with pytest.raises(ValidationError) as raised:
        require_choice("Drop", "kind", ["drop", "live", "pickup"])

    assert raised.value.details[0].reason == "must be one of drop, live, pickup"


@pytest.mark.parametrize("value", ["ops@example.com", "a.b+tag@sub.example.co"])
def test_require_email_accepts_single_addresses(value: str) -> None:
    assert require_email(value) == value


@pytest.mark.parametrize("value", ["ops", "ops@", "a@b@c.com", "ops @example.com"])
def test_require_email_refuses_malformed_addresses(value: str) -> None:
    with pytest.raises(ValidationError):
        require_email(value)


def test_require_timezone_accepts_iana_names_only() -> None:
    assert require_timezone("Africa/Cairo") == "Africa/Cairo"

    with pytest.raises(ValidationError):
        require_timezone("Cairo")


def test_optional_text_allows_none() -> None:
    assert optional_text(None, "seal_number") is None
    assert optional_text(" seal ", "seal_number") == "seal"
