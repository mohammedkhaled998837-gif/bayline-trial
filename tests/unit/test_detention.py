"""Detention arithmetic pinned to exact invoice amounts."""

from __future__ import annotations

import pytest

from bayline.domain.contracts import ContractTier
from bayline.domain.detention import compute_detention
from bayline.errors import ValidationError

DAY = 1440


def test_dwell_within_free_time_is_never_billed() -> None:
    charge = compute_detention(
        dwell_minutes=120,
        free_minutes=120,
        increment_minutes=DAY,
        base_rate_cents=5000,
    )

    assert charge.total_cents == 0
    assert charge.billable_minutes == 0
    assert charge.lines == ()
    assert not charge.is_billable


def test_one_minute_past_free_time_bills_a_whole_increment() -> None:
    charge = compute_detention(
        dwell_minutes=121,
        free_minutes=120,
        increment_minutes=DAY,
        base_rate_cents=5000,
    )

    assert charge.billable_minutes == 1
    assert charge.lines[0].increments == 1
    assert charge.total_cents == 5000


def test_each_started_increment_is_charged() -> None:
    charge = compute_detention(
        dwell_minutes=120 + DAY + 1,
        free_minutes=120,
        increment_minutes=DAY,
        base_rate_cents=5000,
    )

    assert charge.billable_minutes == DAY + 1
    assert charge.lines[0].increments == 2
    assert charge.total_cents == 10000


def test_tiers_take_over_at_their_own_threshold() -> None:
    charge = compute_detention(
        dwell_minutes=4320 + DAY,
        free_minutes=120,
        increment_minutes=DAY,
        base_rate_cents=5000,
        tiers=(ContractTier(after_minutes=4320, rate_cents=7500),),
    )

    assert [line.minutes for line in charge.lines] == [4200, DAY]
    assert [line.rate_cents for line in charge.lines] == [5000, 7500]
    assert [line.increments for line in charge.lines] == [3, 1]
    assert charge.total_cents == 22500


def test_a_tier_below_free_time_does_not_create_a_band() -> None:
    charge = compute_detention(
        dwell_minutes=120 + DAY,
        free_minutes=120,
        increment_minutes=DAY,
        base_rate_cents=5000,
        tiers=(ContractTier(after_minutes=60, rate_cents=9000),),
    )

    assert len(charge.lines) == 1
    assert charge.lines[0].rate_cents == 9000


def test_cap_limits_the_total_and_is_reported() -> None:
    charge = compute_detention(
        dwell_minutes=120 + 5 * DAY,
        free_minutes=120,
        increment_minutes=DAY,
        base_rate_cents=5000,
        cap_cents=20000,
    )

    assert charge.total_cents == 20000
    assert charge.capped


def test_a_capped_charge_still_adds_up_to_its_total() -> None:
    charge = compute_detention(
        dwell_minutes=120 + 5 * DAY,
        free_minutes=120,
        increment_minutes=DAY,
        base_rate_cents=5000,
        cap_cents=20000,
    )

    assert charge.total_cents == 20000
    assert sum(line.amount_cents for line in charge.lines) == 20000


def test_a_cap_above_the_charge_is_not_applied() -> None:
    charge = compute_detention(
        dwell_minutes=120 + DAY,
        free_minutes=120,
        increment_minutes=DAY,
        base_rate_cents=5000,
        cap_cents=20000,
    )

    assert charge.total_cents == 5000
    assert not charge.capped


def test_lines_add_up_to_the_total() -> None:
    charge = compute_detention(
        dwell_minutes=10000,
        free_minutes=240,
        increment_minutes=720,
        base_rate_cents=4500,
        tiers=(
            ContractTier(after_minutes=2880, rate_cents=6000),
            ContractTier(after_minutes=5760, rate_cents=8000),
        ),
    )

    assert sum(line.amount_cents for line in charge.lines) == charge.total_cents
    assert [line.rate_cents for line in charge.lines] == [4500, 6000, 8000]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("dwell_minutes", -1),
        ("dwell_minutes", 60 * 24 * 366),
        ("free_minutes", -1),
        ("increment_minutes", 0),
        ("base_rate_cents", -1),
        ("dwell_minutes", 10.5),
        ("cap_cents", -1),
    ],
)
def test_unusable_terms_fail_loudly(field: str, value: object) -> None:
    arguments: dict[str, object] = {
        "dwell_minutes": 1000,
        "free_minutes": 120,
        "increment_minutes": DAY,
        "base_rate_cents": 5000,
        "cap_cents": None,
    }
    arguments[field] = value

    with pytest.raises(ValidationError):
        compute_detention(**arguments)  # type: ignore[arg-type]
