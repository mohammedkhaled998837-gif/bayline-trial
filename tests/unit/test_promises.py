"""What a carrier promised: a date to wait until, not money.

The promise is the only row in the product that records a debt without moving it, so the
rules are narrow on purpose: an issued bill, an amount inside what is still owed, a day that
has not already gone by, and one ending.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from tests.support import sample_invoice

from bayline.domain.promises import Promise, draft_break, draft_keep, draft_promise
from bayline.errors import ConflictError, ValidationError

TODAY = date(2026, 3, 1)
LATER = date(2026, 3, 20)


def _promise(**changes: object) -> Promise:
    base: dict[str, object] = {
        "id": "prm_1",
        "facility_id": "fac_1",
        "invoice_id": "inv_1",
        "carrier_id": "car_1",
        "amount_cents": 5000,
        "promised_for": LATER,
        "note": "",
        "created_at": datetime(2026, 3, 1, tzinfo=timezone.utc),
    }
    base.update(changes)
    return Promise(**base)  # type: ignore[arg-type]


def test_a_promise_inside_the_balance_is_accepted() -> None:
    cents, note = draft_promise(
        amount="20.00",
        promised_for=LATER,
        note="  the cheque clears  ",
        invoice=sample_invoice(),
        credited_cents=0,
        paid_cents=0,
        refunded_cents=0,
        written_off_cents=0,
        today=TODAY,
    )

    assert cents == 2000
    assert note == "the cheque clears"


def test_a_promise_cannot_pass_what_the_invoice_still_owes() -> None:
    try:
        draft_promise(
            amount="60.00",
            promised_for=LATER,
            note="",
            invoice=sample_invoice(),
            credited_cents=0,
            paid_cents=0,
            refunded_cents=0,
            written_off_cents=0,
            today=TODAY,
        )
    except ConflictError as refused:
        assert "left to promise" in refused.message
    else:  # pragma: no cover - the refusal is the point
        raise AssertionError("a promise above the balance was accepted")


def test_a_write_off_leaves_less_to_promise() -> None:
    cents, _note = draft_promise(
        amount="30.00",
        promised_for=LATER,
        note="",
        invoice=sample_invoice(),
        credited_cents=0,
        paid_cents=0,
        refunded_cents=0,
        written_off_cents=2000,
        today=TODAY,
    )

    assert cents == 3000


def test_a_draft_invoice_carries_no_debt_to_promise() -> None:
    try:
        draft_promise(
            amount="10.00",
            promised_for=LATER,
            note="",
            invoice=sample_invoice(status="draft"),
            credited_cents=0,
            paid_cents=0,
            refunded_cents=0,
            written_off_cents=0,
            today=TODAY,
        )
    except ConflictError as refused:
        assert "needs an issued invoice" in refused.message
    else:  # pragma: no cover - the refusal is the point
        raise AssertionError("a promise on a draft was accepted")


def test_a_promise_cannot_be_for_a_day_that_has_passed() -> None:
    try:
        draft_promise(
            amount="10.00",
            promised_for=date(2026, 2, 27),
            note="",
            invoice=sample_invoice(),
            credited_cents=0,
            paid_cents=0,
            refunded_cents=0,
            written_off_cents=0,
            today=TODAY,
        )
    except ValidationError as refused:
        assert "already passed" in refused.message
    else:  # pragma: no cover - the refusal is the point
        raise AssertionError("a promise for a past day was accepted")


def test_a_promise_cannot_be_for_nothing() -> None:
    try:
        draft_promise(
            amount="0",
            promised_for=LATER,
            note="",
            invoice=sample_invoice(),
            credited_cents=0,
            paid_cents=0,
            refunded_cents=0,
            written_off_cents=0,
            today=TODAY,
        )
    except ValidationError:
        pass
    else:  # pragma: no cover - the refusal is the point
        raise AssertionError("a promise of nothing was accepted")


def test_a_note_that_is_too_long_is_refused() -> None:
    try:
        draft_promise(
            amount="10.00",
            promised_for=LATER,
            note="x" * 201,
            invoice=sample_invoice(),
            credited_cents=0,
            paid_cents=0,
            refunded_cents=0,
            written_off_cents=0,
            today=TODAY,
        )
    except ValidationError as refused:
        assert "200 characters" in refused.message
    else:  # pragma: no cover - the refusal is the point
        raise AssertionError("an overlong note was accepted")


def test_an_open_promise_can_be_kept() -> None:
    draft_keep(_promise())


def test_a_kept_promise_cannot_be_kept_again() -> None:
    try:
        draft_keep(_promise(kept_at=datetime(2026, 3, 20, tzinfo=timezone.utc)))
    except ConflictError as refused:
        assert "already kept" in refused.message
    else:  # pragma: no cover - the refusal is the point
        raise AssertionError("a kept promise was kept twice")


def test_a_promise_can_only_be_broken_once_and_needs_a_reason() -> None:
    promise = _promise()
    assert draft_break(promise, reason="paid half") == "paid half"

    try:
        draft_break(promise, reason="   ")
    except ValidationError as refused:
        assert "what the carrier did" in refused.message
    else:  # pragma: no cover - the refusal is the point
        raise AssertionError("a broken promise without a reason was accepted")

    broken = _promise(broken_at=datetime(2026, 3, 21, tzinfo=timezone.utc))
    try:
        draft_break(broken, reason="late")
    except ConflictError as refused:
        assert "already marked broken" in refused.message
    else:  # pragma: no cover - the refusal is the point
        raise AssertionError("a broken promise was broken twice")


def test_the_state_of_a_promise_reads_from_how_it_ended() -> None:
    assert _promise().state == "open"
    assert _promise(kept_at=datetime(2026, 3, 20, tzinfo=timezone.utc)).state == "kept"
    assert _promise(broken_at=datetime(2026, 3, 21, tzinfo=timezone.utc)).state == "broken"


def test_a_second_open_promise_on_one_bill_is_refused() -> None:
    """Two days to wait for on one invoice leave the collector no day to trust."""

    waiting = _promise()

    try:
        draft_promise(
            amount="10.00",
            promised_for=date(2026, 3, 25),
            note="",
            invoice=sample_invoice(),
            credited_cents=0,
            paid_cents=0,
            refunded_cents=0,
            written_off_cents=0,
            today=TODAY,
            open_promises=[waiting],
        )
    except ConflictError as refused:
        assert "already has a promise for 2026-03-20" in refused.message
    else:  # pragma: no cover - the refusal is the point
        raise AssertionError("a second open promise was accepted")


def test_a_promise_that_ended_does_not_block_the_next_one() -> None:
    """A carrier that promised again after breaking the first has a new day to keep."""

    broken = _promise(broken_at=datetime(2026, 3, 21, tzinfo=timezone.utc))

    cents, _note = draft_promise(
        amount="10.00",
        promised_for=date(2026, 3, 25),
        note="",
        invoice=sample_invoice(),
        credited_cents=0,
        paid_cents=0,
        refunded_cents=0,
        written_off_cents=0,
        today=TODAY,
        open_promises=[broken],
    )

    assert cents == 1000
