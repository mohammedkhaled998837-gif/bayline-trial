"""The credit limit rule: the money after the bill, not the bill alone.

The rule is one function so the command, the preview and any report that explains a refusal
read the same arithmetic. A carrier with no limit is never over one, which is why setting a
limit is the only thing that can refuse a bill.
"""

from __future__ import annotations

from datetime import datetime, timezone

from bayline.domain.carriers import Carrier, draft_credit_limit, over_the_limit
from bayline.errors import ValidationError


def _carrier(limit: int) -> Carrier:
    moment = datetime(2026, 3, 1, tzinfo=timezone.utc)
    return Carrier(
        id="car_1",
        code="ACME",
        name="Acme Haulage",
        scac="ACME",
        contact_email=None,
        status="active",
        created_at=moment,
        updated_at=moment,
        credit_limit_cents=limit,
    )


def test_a_carrier_with_no_limit_is_never_over_one() -> None:
    assert not over_the_limit(_carrier(0), outstanding_cents=10_000_000, new_total_cents=5000)


def test_the_room_is_what_is_left_after_what_is_owed() -> None:
    carrier = _carrier(10_000)

    assert not over_the_limit(carrier, outstanding_cents=9000, new_total_cents=1000)
    assert over_the_limit(carrier, outstanding_cents=9000, new_total_cents=1500)


def test_a_limit_is_money_and_zero_clears_it() -> None:
    assert draft_credit_limit("250.00") == 25000
    assert draft_credit_limit(0) == 0
    assert draft_credit_limit("") == 0


def test_a_limit_below_zero_is_refused() -> None:
    try:
        draft_credit_limit("-5.00")
    except ValidationError as refused:
        assert "below zero" in refused.message
    else:  # pragma: no cover - the refusal is the point
        raise AssertionError("a negative limit was accepted")
