"""One rule for "does this invoice still count", read by every report.

Each report used to spell the void comparison itself. These tests hold the two predicates to
the four statuses, and then prove two of the reports agree about a voided bill.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from tests.support import billed_invoice, build_site

from bayline.domain.invoicing import charged, stands
from bayline.services.invoicing import void_invoice
from bayline.services.reports_billing import line_mix_report, tax_report
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)
WINDOW = {"start": MOMENT - timedelta(days=120), "end": MOMENT + timedelta(days=120)}


class _Invoice:
    """The one attribute the two predicates read."""

    def __init__(self, status: str) -> None:
        self.status = status


def test_only_a_void_invoice_fails_to_stand() -> None:
    assert [stands(_Invoice(status)) for status in ("draft", "issued", "paid", "void")] == [
        True,
        True,
        True,
        False,
    ]


def test_a_draft_has_not_been_charged_and_a_void_never_will_be() -> None:
    assert [charged(_Invoice(status)) for status in ("draft", "issued", "paid", "void")] == [
        False,
        True,
        True,
        False,
    ]


def test_the_reports_drop_the_same_voided_bill(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    assert tax_report(database, site["facility"], **WINDOW).invoices == 1
    assert line_mix_report(database, site["facility"], **WINDOW)

    void_invoice(database, invoice.id, actor="amira", moment=MOMENT)

    assert tax_report(database, site["facility"], **WINDOW).invoices == 0
    assert line_mix_report(database, site["facility"], **WINDOW) == []


def test_the_credit_rule_is_the_charged_rule(database: Database) -> None:
    """A credit needs a charged invoice, which is the same rule the money paths read."""

    from bayline.domain.credits import CREDITABLE_STATUSES
    from bayline.domain.invoicing import OWING_STATUSES

    assert CREDITABLE_STATUSES is OWING_STATUSES

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    void_invoice(database, invoice.id, actor="amira", moment=MOMENT)

    from bayline.errors import ConflictError
    from bayline.services.credits import issue_credit_note

    with pytest.raises(ConflictError, match="void"):
        issue_credit_note(
            database, invoice.id, amount="5.00", reason="goodwill", actor="amira", moment=MOMENT
        )


def test_no_money_path_compares_the_status_list_itself() -> None:
    """Every "was this invoice charged" question goes through `charged`.

    The statuses were spelled out at a dozen call sites across the payment, settlement,
    integrity, digest and report paths. Reading the tuple directly is how one of them ends up
    with a rule of its own, so this test fails if a new one appears.
    """

    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "src" / "bayline"
    offenders = [
        str(path.relative_to(root))
        for path in root.rglob("*.py")
        if path.name != "invoicing.py" and "OWING_STATUSES" in path.read_text(encoding="utf-8")
    ]

    assert offenders == ["domain/credits.py"]


def test_a_refund_stops_a_void_the_way_applied_money_does(database: Database) -> None:
    """Money that has left the site cannot be un-spent by taking the bill back.

    The void rule only counted money applied. A refund on the invoice left the void free to
    run, and the money check then reported a refund sitting on a withdrawn bill. Both figures
    block it now, and the preview says so before the operator runs the command.
    """

    from bayline.errors import ConflictError
    from bayline.services.invoicing import void_preview
    from bayline.services.payments import allocate_payment, receive_payment, unapply_payment
    from bayline.services.refunds import create_refund

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)
    allocate_payment(database, receipt.id, invoice.id, amount="50.00", actor="amira", moment=MOMENT)
    create_refund(
        database, invoice.id, amount="10.00", reason="goodwill", actor="amira", moment=MOMENT
    )
    unapply_payment(
        database,
        receipt.id,
        invoice.id,
        amount="50.00",
        reason="wrong bill",
        actor="amira",
        moment=MOMENT,
    )

    preview = void_preview(database, invoice.id)
    assert (preview.applied_cents, preview.refunded_cents, preview.blocked) == (0, 1000, True)
    with pytest.raises(ConflictError, match="refunded against it"):
        void_invoice(database, invoice.id, actor="amira", moment=MOMENT)
