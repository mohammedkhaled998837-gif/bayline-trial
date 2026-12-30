"""What blocks a void, in its own module.

The rule that stops a bill being taken back once money has moved, and the preview that shows
it, used to live inside the invoice module. These tests hold the rule to the two figures that
block it and to the preview agreeing with the command.
"""

from __future__ import annotations

from datetime import datetime, timezone

from tests.support import billed_invoice, build_site

from bayline.domain.invoicing_void import VoidPreview, void_blocked
from bayline.services.invoicing import void_preview
from bayline.services.payments import allocate_payment, receive_payment
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_nothing_blocks_a_void_on_a_bill_nothing_touched() -> None:
    assert void_blocked(applied_cents=0, refunded_cents=0) is False


def test_either_figure_blocks_it() -> None:
    assert void_blocked(applied_cents=1) is True
    assert void_blocked(applied_cents=0, refunded_cents=1) is True


def test_the_preview_reads_the_rule_the_command_uses(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(database, invoice.id, amount="20.00", actor="amira", moment=MOMENT)
    allocate_payment(database, receipt.id, invoice.id, amount="20.00", actor="amira", moment=MOMENT)

    preview = void_preview(database, invoice.id)

    assert isinstance(preview, VoidPreview)
    assert preview.blocked is void_blocked(applied_cents=preview.applied_cents)
