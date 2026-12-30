"""Writing off a receivable: the one movement that is neither a credit nor a refund.

Nothing goes back to the carrier and no money leaves the account; the site stops carrying
the debt. The rules are what keeps that honest: only a charged invoice, never more than it
owes, and always a reason the books can read.
"""

from __future__ import annotations

from tests.support import sample_invoice

from bayline.domain.invoicing import outstanding_cents
from bayline.domain.write_offs import draft_write_off
from bayline.errors import ConflictError, ValidationError


def test_a_write_off_takes_the_balance_down_by_what_was_written() -> None:
    invoice = sample_invoice()

    assert outstanding_cents(invoice, written_off_cents=2000) == 3000


def test_a_write_off_cannot_pass_what_the_invoice_still_owes() -> None:
    invoice = sample_invoice()

    try:
        draft_write_off(
            amount=6000,
            reason="gone",
            invoice=invoice,
            credited_cents=0,
            paid_cents=0,
            refunded_cents=0,
        )
    except ConflictError as refused:
        assert "left to write off" in refused.message
    else:  # pragma: no cover - the refusal is the point
        raise AssertionError("a write-off above the balance was accepted")


def test_a_draft_invoice_carries_no_debt_to_write_off() -> None:
    invoice = sample_invoice(status="draft")

    try:
        draft_write_off(
            amount=1000,
            reason="gone",
            invoice=invoice,
            credited_cents=0,
            paid_cents=0,
            refunded_cents=0,
        )
    except ConflictError as refused:
        assert "only an issued invoice" in refused.message
    else:  # pragma: no cover
        raise AssertionError("a draft invoice was written off")


def test_a_write_off_of_nothing_is_not_a_decision() -> None:
    invoice = sample_invoice()

    try:
        draft_write_off(
            amount=0,
            reason="gone",
            invoice=invoice,
            credited_cents=0,
            paid_cents=0,
            refunded_cents=0,
        )
    except ValidationError as refused:
        assert "more than zero" in refused.message
    else:  # pragma: no cover
        raise AssertionError("a zero write-off was accepted")


def test_a_write_off_says_why() -> None:
    invoice = sample_invoice()

    try:
        draft_write_off(
            amount=1000,
            reason="   ",
            invoice=invoice,
            credited_cents=0,
            paid_cents=0,
            refunded_cents=0,
        )
    except ValidationError as refused:
        assert "why" in refused.message
    else:  # pragma: no cover
        raise AssertionError("a write-off with no reason was accepted")


def test_a_write_off_is_stored_against_the_invoice_and_leaves_it_issued(database) -> None:
    """The bill keeps its number and its status; only what it owes moves."""

    from datetime import datetime, timezone

    from tests.support import billed_invoice, build_site

    from bayline.services.billing import outstanding_cents
    from bayline.services.integrity import check_money
    from bayline.services.write_offs import write_off_invoice

    moment = datetime(2026, 3, 2, 9, tzinfo=timezone.utc)
    site = build_site(database, moment)
    invoice = billed_invoice(database, site, moment)

    write_off = write_off_invoice(
        database,
        invoice.id,
        amount=5000,
        reason="carrier dissolved",
        actor="amira",
        moment=moment,
    )

    assert write_off.amount_cents == 5000
    assert outstanding_cents(database, invoice.id) == 0
    assert check_money(database) == []


def test_the_statement_counts_the_write_off_and_still_agrees(database) -> None:
    """The statement is what the carrier owes, so a written-off debt comes off it there too."""

    from datetime import datetime, timezone

    from tests.support import billed_invoice, build_site

    from bayline.services.integrity import check_money
    from bayline.services.statements import carrier_statement
    from bayline.services.write_offs import write_off_invoice

    moment = datetime(2026, 3, 2, 9, tzinfo=timezone.utc)
    site = build_site(database, moment)
    invoice = billed_invoice(database, site, moment)
    write_off_invoice(
        database,
        invoice.id,
        amount=5000,
        reason="carrier dissolved",
        actor="amira",
        moment=moment,
    )

    statement = carrier_statement(
        database,
        site["carrier"],
        start=datetime(2026, 1, 1, tzinfo=timezone.utc),
        end=datetime(2027, 1, 1, tzinfo=timezone.utc),
    )

    assert statement.closing_balance_cents == 0
    assert check_money(database) == []


def test_the_week_the_debt_was_given_up_on_owes_that_much_less(database) -> None:
    """A write-off moves the week's net the way a credit does, and the page says so."""

    from datetime import datetime, timezone

    from tests.support import billed_invoice, build_site

    from bayline.domain.digest import WeekMovement
    from bayline.services.digest import weekly_digest
    from bayline.services.write_offs import write_off_invoice

    moment = datetime(2026, 3, 2, 9, tzinfo=timezone.utc)
    site = build_site(database, moment)
    invoice = billed_invoice(database, site, moment)
    write_off_invoice(
        database,
        invoice.id,
        amount=5000,
        reason="carrier dissolved",
        actor="amira",
        moment=moment,
    )

    digest = weekly_digest(database, as_of=moment, days=7)

    assert digest.movement.written_off_cents == 5000
    assert (
        digest.movement.net_cents
        == WeekMovement(
            invoices_issued=1,
            billed_cents=5000,
            credited_cents=0,
            collected_cents=0,
            refunded_cents=0,
            written_off_cents=5000,
        ).net_cents
    )


def test_the_invoice_trail_reaches_its_last_line_through_the_write_off(database) -> None:
    """The history runs a balance, so every movement that moved it has to be on the list."""

    from datetime import datetime, timezone

    from tests.support import billed_invoice, build_site

    from bayline.services.invoice_history import history_for_invoice
    from bayline.services.write_offs import write_off_invoice

    moment = datetime(2026, 3, 2, 9, tzinfo=timezone.utc)
    site = build_site(database, moment)
    invoice = billed_invoice(database, site, moment)
    write_off_invoice(
        database,
        invoice.id,
        amount=2000,
        reason="carrier dissolved",
        actor="amira",
        moment=moment,
    )

    entries = history_for_invoice(database, invoice.id)

    assert entries[-1].kind == "write-off"
    assert entries[-1].balance_cents == 3000


def test_a_write_off_can_be_taken_back_and_stops_counting(database) -> None:
    """A carrier that pays after all puts the debt back on the books, not on a second row."""

    from datetime import datetime, timezone

    from tests.support import billed_invoice, build_site

    from bayline.services.billing import outstanding_cents
    from bayline.services.write_offs import reverse_write_off, write_off_invoice

    moment = datetime(2026, 3, 2, 9, tzinfo=timezone.utc)
    site = build_site(database, moment)
    invoice = billed_invoice(database, site, moment)
    written = write_off_invoice(
        database,
        invoice.id,
        amount=2000,
        reason="carrier dissolved",
        actor="amira",
        moment=moment,
    )
    assert outstanding_cents(database, invoice.id) == 3000

    reversed_row = reverse_write_off(
        database, written.id, reason="carrier paid after all", actor="amira", moment=moment
    )

    assert reversed_row.reversed_at is not None
    assert outstanding_cents(database, invoice.id) == 5000


def test_a_write_off_cannot_be_taken_back_twice(database) -> None:
    """Two corrections of one decision is not a correction."""

    from datetime import datetime, timezone

    from tests.support import billed_invoice, build_site

    from bayline.errors import ConflictError
    from bayline.services.write_offs import reverse_write_off, write_off_invoice

    moment = datetime(2026, 3, 2, 9, tzinfo=timezone.utc)
    site = build_site(database, moment)
    invoice = billed_invoice(database, site, moment)
    written = write_off_invoice(
        database,
        invoice.id,
        amount=2000,
        reason="carrier dissolved",
        actor="amira",
        moment=moment,
    )
    reverse_write_off(database, written.id, reason="paid after all", actor="amira", moment=moment)

    try:
        reverse_write_off(
            database, written.id, reason="paid after all", actor="amira", moment=moment
        )
    except ConflictError as refused:
        assert "already reversed" in refused.message
    else:  # pragma: no cover
        raise AssertionError("a second reversal was accepted")


def test_the_statement_and_the_trail_both_show_the_debt_coming_back(database) -> None:
    """A reversal has to be a movement, or the closing balance stays short for ever."""

    from datetime import datetime, timezone

    from tests.support import billed_invoice, build_site

    from bayline.services.integrity import check_money
    from bayline.services.invoice_history import history_for_invoice
    from bayline.services.statements import carrier_statement
    from bayline.services.write_offs import reverse_write_off, write_off_invoice

    moment = datetime(2026, 3, 2, 9, tzinfo=timezone.utc)
    site = build_site(database, moment)
    invoice = billed_invoice(database, site, moment)
    written = write_off_invoice(
        database,
        invoice.id,
        amount=2000,
        reason="carrier dissolved",
        actor="amira",
        moment=moment,
    )
    reverse_write_off(database, written.id, reason="paid after all", actor="amira", moment=moment)

    statement = carrier_statement(
        database,
        site["carrier"],
        start=datetime(2026, 1, 1, tzinfo=timezone.utc),
        end=datetime(2027, 1, 1, tzinfo=timezone.utc),
    )
    entries = history_for_invoice(database, invoice.id)

    assert statement.closing_balance_cents == 5000
    assert [entry.kind for entry in entries][-2:] == ["write-off", "write-off-reversed"]
    assert entries[-1].balance_cents == 5000
    assert check_money(database) == []


def test_the_report_leaves_out_a_write_off_that_was_taken_back(database) -> None:
    """The report is what the month lost; a decision undone did not cost anything."""

    from datetime import datetime, timezone

    from tests.support import billed_invoice, build_site

    from bayline.services.reports_write_offs import write_off_rows
    from bayline.services.write_offs import reverse_write_off, write_off_invoice

    moment = datetime(2026, 3, 2, 9, tzinfo=timezone.utc)
    site = build_site(database, moment)
    invoice = billed_invoice(database, site, moment)
    kept = write_off_invoice(
        database,
        invoice.id,
        amount=1000,
        reason="first",
        actor="amira",
        moment=moment,
    )
    undone = write_off_invoice(
        database,
        invoice.id,
        amount=1000,
        reason="second",
        actor="amira",
        moment=moment,
    )
    reverse_write_off(database, undone.id, reason="paid after all", actor="amira", moment=moment)

    rows = write_off_rows(
        database,
        site["facility"],
        start=datetime(2026, 1, 1, tzinfo=timezone.utc),
        end=datetime(2027, 1, 1, tzinfo=timezone.utc),
    )

    assert [row.id for row in rows] == [kept.id]


def test_the_week_and_the_month_stop_counting_a_reversed_write_off(database) -> None:
    """Both the digest and the close read what still stands, not what was once decided."""

    from datetime import datetime, timezone

    from tests.support import billed_invoice, build_site

    from bayline.services.close import close_month, month_window
    from bayline.services.digest import weekly_digest
    from bayline.services.write_offs import reverse_write_off, write_off_invoice

    moment = datetime(2026, 3, 2, 9, tzinfo=timezone.utc)
    site = build_site(database, moment)
    invoice = billed_invoice(database, site, moment)
    written = write_off_invoice(
        database,
        invoice.id,
        amount=5000,
        reason="carrier dissolved",
        actor="amira",
        moment=moment,
    )
    reverse_write_off(database, written.id, reason="paid after all", actor="amira", moment=moment)

    digest = weekly_digest(database, as_of=moment, days=7)
    pack = close_month(
        database,
        site["facility"],
        window=month_window("2026-03", "UTC"),
    )

    assert digest.movement.written_off_cents == 0
    assert pack.written_off_cents == 0
