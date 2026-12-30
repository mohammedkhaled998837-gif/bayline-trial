"""The order of the morning list, which is a decision rather than a sort.

A promise the carrier did not keep is the first call, then a dispute blocking a bill, then an
account past its credit limit - a decision the site owes before it sends another reminder - and
the plain late bills last, oldest first, with the money breaking the tie.
"""

from __future__ import annotations

from bayline.domain.worklist import (
    CHASE,
    DISPUTE,
    OVER_LIMIT,
    PROMISE_PAST_ITS_DAY,
    WorkItem,
    worklist,
)


def _item(kind: str, *, days: int = 1, cents: int = 1000, code: str = "") -> WorkItem:
    return WorkItem(
        kind=kind,
        carrier_id="car_1",
        subject="ALX-2026-00001",
        days=days,
        amount_cents=cents,
        note="",
        site_code=code,
    )


def test_the_kinds_keep_their_order_however_old_they_are() -> None:
    rows = [
        _item(CHASE, days=90),
        _item(OVER_LIMIT, days=1),
        _item(DISPUTE, days=2),
        _item(PROMISE_PAST_ITS_DAY, days=3),
    ]

    assert [row.kind for row in worklist(rows)] == [
        PROMISE_PAST_ITS_DAY,
        DISPUTE,
        OVER_LIMIT,
        CHASE,
    ]


def test_the_older_call_comes_before_the_newer_one_of_the_same_kind() -> None:
    rows = [_item(CHASE, days=5), _item(CHASE, days=40)]

    assert [row.days for row in worklist(rows)] == [40, 5]


def test_the_money_breaks_a_tie_on_age() -> None:
    rows = [_item(CHASE, days=5, cents=1000), _item(CHASE, days=5, cents=9000)]

    assert [row.amount_cents for row in worklist(rows)] == [9000, 1000]


def test_the_site_breaks_the_last_tie() -> None:
    rows = [_item(CHASE, code="SOUTH"), _item(CHASE, code="ALX")]

    assert [row.site_code for row in worklist(rows)] == ["ALX", "SOUTH"]
