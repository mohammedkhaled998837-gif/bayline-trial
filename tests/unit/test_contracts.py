"""Contract terms, effective ranges and overlap detection."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from bayline.domain.contracts import (
    Contract,
    ContractTier,
    activate,
    draft_contract,
    validate_tiers,
    void,
)
from bayline.errors import ValidationError

START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _contract(**changes: object) -> Contract:
    base: dict[str, object] = {
        "id": "con_01J8Z3K4M5N6P7Q8R9S0T1V2W3",
        "facility_id": "fac_a",
        "carrier_id": "car_b",
        "code": "STD",
        "effective_from": START,
        "effective_to": None,
        "free_minutes": 120,
        "per_diem_rate_cents": 5000,
        "per_diem_increment_minutes": 1440,
        "max_per_diem_cents": None,
        "status": "active",
        "created_at": START,
        "updated_at": START,
        "tiers": (),
    }
    base.update(changes)
    return Contract(**base)  # type: ignore[arg-type]


def _draft(**changes: object) -> object:
    base: dict[str, object] = {
        "facility_id": "fac_a",
        "carrier_id": "car_b",
        "code": "std",
        "effective_from": START,
        "effective_to": None,
        "free_minutes": 120,
        "per_diem_rate_cents": 5000,
        "per_diem_increment_minutes": 1440,
    }
    base.update(changes)
    return draft_contract(**base)  # type: ignore[arg-type]


def test_draft_contract_normalises_the_code_and_keeps_terms() -> None:
    draft = _draft(tiers=(ContractTier(after_minutes=2880, rate_cents=7500),))

    assert draft.code == "STD"
    assert draft.free_minutes == 120
    assert draft.tiers[0].rate_cents == 7500


def test_draft_contract_refuses_a_reversed_effective_range() -> None:
    with pytest.raises(ValidationError) as raised:
        _draft(effective_to=START - timedelta(days=1))

    assert raised.value.details[0].field == "effective_to"


def test_draft_contract_refuses_a_naive_effective_from() -> None:
    with pytest.raises(ValidationError) as raised:
        _draft(effective_from=datetime(2026, 1, 1))

    assert raised.value.details[0].field == "effective_from"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("free_minutes", -1),
        ("free_minutes", 60 * 24 * 31),
        ("per_diem_rate_cents", -1),
        ("per_diem_increment_minutes", 0),
        ("max_per_diem_cents", -5),
    ],
)
def test_draft_contract_refuses_unusable_terms(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        _draft(**{field: value})


def test_tiers_must_increase_strictly() -> None:
    with pytest.raises(ValidationError):
        validate_tiers(
            (
                ContractTier(after_minutes=2880, rate_cents=7500),
                ContractTier(after_minutes=2880, rate_cents=9000),
            )
        )


def test_tiers_refuse_a_negative_rate() -> None:
    with pytest.raises(ValidationError):
        validate_tiers((ContractTier(after_minutes=100, rate_cents=-1),))


def test_covers_uses_a_half_open_effective_range() -> None:
    contract = _contract(effective_to=START + timedelta(days=30))

    assert contract.covers(START)
    assert contract.covers(START + timedelta(days=29, hours=23))
    assert not contract.covers(START + timedelta(days=30))
    assert not contract.covers(START - timedelta(seconds=1))


def test_open_ended_contract_covers_everything_after_its_start() -> None:
    contract = _contract()

    assert contract.covers(START + timedelta(days=4000))


def test_overlapping_ranges_for_the_same_pair_are_detected() -> None:
    first = _contract(effective_to=START + timedelta(days=30))
    second = _contract(
        id="con_second",
        effective_from=START + timedelta(days=29),
        effective_to=START + timedelta(days=60),
    )

    assert first.overlaps(second)
    assert second.overlaps(first)


def test_touching_ranges_do_not_overlap() -> None:
    first = _contract(effective_to=START + timedelta(days=30))
    second = _contract(id="con_second", effective_from=START + timedelta(days=30))

    assert not first.overlaps(second)


def test_void_and_draft_contracts_never_overlap() -> None:
    first = _contract(status="void")
    second = _contract(id="con_second", effective_from=START + timedelta(days=1))

    assert not first.overlaps(second)


def test_contracts_for_different_pairs_never_overlap() -> None:
    first = _contract()
    second = _contract(id="con_second", carrier_id="car_other")

    assert not first.overlaps(second)


def test_activate_and_void_change_only_the_status() -> None:
    draft = _contract(status="draft")

    assert activate(draft).status == "active"
    assert void(draft).status == "void"
    assert activate(draft).id == draft.id
