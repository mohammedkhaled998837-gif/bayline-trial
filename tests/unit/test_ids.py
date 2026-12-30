"""Identifier shape, ordering and timestamp recovery."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from bayline.domain.ids import CROCKFORD, ID_LENGTH, id_timestamp, is_valid_id, new_id
from bayline.errors import ValidationError

MOMENT = datetime(2026, 3, 1, 12, 0, 0, tzinfo=timezone.utc)


def test_new_id_has_prefix_and_fixed_length_body() -> None:
    identifier = new_id("fac", moment=MOMENT, random_bytes=bytes(range(10)))

    prefix, _, body = identifier.partition("_")

    assert prefix == "fac"
    assert len(body) == ID_LENGTH
    assert all(character in CROCKFORD for character in body)
    assert is_valid_id(identifier, "fac")


def test_new_id_is_deterministic_for_fixed_inputs() -> None:
    first = new_id("dr", moment=MOMENT, random_bytes=b"\x00" * 10)
    second = new_id("dr", moment=MOMENT, random_bytes=b"\x00" * 10)

    assert first == second
    assert first.startswith("dr_")


def test_identifiers_sort_by_creation_instant() -> None:
    early = new_id("apt", moment=MOMENT, random_bytes=b"\xff" * 10)
    late = new_id("apt", moment=MOMENT + timedelta(milliseconds=1), random_bytes=b"\x00" * 10)

    assert early < late


def test_identifier_timestamp_round_trips_to_the_millisecond() -> None:
    moment = datetime(2026, 3, 1, 12, 0, 0, 250000, tzinfo=timezone.utc)

    assert id_timestamp(new_id("inv", moment=moment), "inv") == moment


def test_is_valid_id_rejects_other_prefixes_and_shapes() -> None:
    identifier = new_id("fac", moment=MOMENT)

    assert not is_valid_id(identifier, "car")
    assert not is_valid_id("fac_short", "fac")
    assert not is_valid_id("fac_" + "U" * ID_LENGTH, "fac")
    assert not is_valid_id("", "fac")


@pytest.mark.parametrize("prefix", ["", "toolongprefix", "fa1"])
def test_new_id_refuses_unusable_prefixes(prefix: str) -> None:
    with pytest.raises(ValidationError):
        new_id(prefix, moment=MOMENT)


def test_new_id_refuses_naive_moments_and_wrong_entropy() -> None:
    with pytest.raises(ValidationError):
        new_id("fac", moment=datetime(2026, 3, 1, 12, 0, 0))
    with pytest.raises(ValidationError):
        new_id("fac", moment=MOMENT, random_bytes=b"\x00")


def test_id_timestamp_refuses_a_foreign_identifier() -> None:
    with pytest.raises(ValidationError):
        id_timestamp("car_01J8Z3K4M5N6P7Q8R9S0T1V2W3", "fac")
