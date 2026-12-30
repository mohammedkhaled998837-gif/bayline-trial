"""One rule for the room under a credit limit, shared by every surface that reads it.

The account page, the credit report and the issue check all ask the same question: given a
limit and what the carrier owes, what is left? Answering it in three places let two of them
clamp at zero and one go negative, so the same carrier read as full on one page and past the
limit on another. The rule lives here once.
"""

from __future__ import annotations

from bayline.domain.carriers import credit_room
from bayline.domain.reports_credit import CarrierCredit


def test_no_limit_is_not_the_same_as_no_room() -> None:
    assert credit_room(0, 5000) is None


def test_the_room_is_what_the_limit_leaves() -> None:
    assert credit_room(8000, 5000) == 3000


def test_a_carrier_past_its_limit_has_negative_room() -> None:
    assert credit_room(1000, 5000) == -4000


def test_a_carrier_exactly_at_its_limit_has_no_room_left_and_is_not_over() -> None:
    assert credit_room(5000, 5000) == 0


def test_the_report_row_reads_the_same_rule() -> None:
    row = CarrierCredit(carrier_id="car-1", code="ACME", limit_cents=1000, outstanding_cents=5000)

    assert row.room_cents == credit_room(1000, 5000)
    assert row.over is True


def test_the_report_row_says_nothing_about_room_when_no_limit_was_set() -> None:
    row = CarrierCredit(carrier_id="car-1", code="ACME", limit_cents=0, outstanding_cents=5000)

    assert row.room_cents is None
    assert row.over is False
