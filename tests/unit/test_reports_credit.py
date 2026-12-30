"""The credit rows: who is over, who is close, and who has no ceiling at all.

The order is the point of the reading: an account past its limit starts the conversation, then
the one nearest its ceiling, then the rest by what they owe. A carrier with no limit is still a
row when it owes something, because a balance with no ceiling on it is worth seeing.
"""

from __future__ import annotations

from datetime import datetime, timezone

from bayline.domain.carriers import Carrier
from bayline.domain.reports_credit import credit_rows

MOMENT = datetime(2026, 3, 1, tzinfo=timezone.utc)


def _carrier(code: str, limit: int) -> Carrier:
    return Carrier(
        id=f"car_{code}",
        code=code,
        name=f"{code} Haulage",
        scac=None,
        contact_email=None,
        status="active",
        created_at=MOMENT,
        updated_at=MOMENT,
        credit_limit_cents=limit,
    )


def test_the_accounts_over_their_limit_come_first() -> None:
    rows = credit_rows(
        [
            (_carrier("ROOMY", 100_000), 1000),
            (_carrier("OVER", 1000), 5000),
            (_carrier("TIGHT", 6000), 5000),
        ]
    )

    assert [row.code for row in rows] == ["OVER", "TIGHT", "ROOMY"]


def test_a_carrier_with_no_limit_has_no_room_and_is_never_over() -> None:
    rows = credit_rows([(_carrier("FREE", 0), 9000)])

    assert rows[0].room_cents is None
    assert rows[0].over is False


def test_a_carrier_with_nothing_owed_and_no_limit_is_not_a_row() -> None:
    assert credit_rows([(_carrier("IDLE", 0), 0)]) == []


def test_a_limit_above_the_balance_reports_the_room_left() -> None:
    rows = credit_rows([(_carrier("TIGHT", 8000), 5000)])

    assert rows[0].room_cents == 3000
