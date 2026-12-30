"""What a bill owed before the site stopped carrying any of it.

The balance itself is one function; this is the same sum with the write-offs left out, and
the money check reads it twice. The tests hold it to the same arithmetic, so a change to one
cannot quietly make the other wrong.
"""

from __future__ import annotations

from dataclasses import replace

from tests.support import MOMENT, billed_invoice, build_site

from bayline.services.billing import outstanding_for, owed_before_write_offs
from bayline.services.credits import issue_credit_note
from bayline.services.payments import record_payment
from bayline.services.write_offs import write_off_invoice
from bayline.store.db import Database


def test_a_fresh_bill_owes_its_whole_total_before_write_offs(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)

    assert owed_before_write_offs(database, invoice) == 5000
    assert outstanding_for(database, invoice) == 5000


def test_a_write_off_leaves_the_owed_before_it_alone(database: Database) -> None:
    """The write-off is what the two readings differ by, and nothing else."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    write_off_invoice(
        database,
        invoice.id,
        amount="20.00",
        reason="carrier dissolved",
        actor="amira",
        moment=MOMENT,
    )

    assert owed_before_write_offs(database, invoice) == 5000
    assert outstanding_for(database, invoice) == 3000


def test_credits_and_receipts_count_in_both_readings(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    issue_credit_note(
        database,
        invoice.id,
        amount="5.00",
        reason="door was late",
        actor="amira",
        moment=MOMENT,
    )
    record_payment(
        database,
        invoice.id,
        amount="15.00",
        reference="TRX-1",
        actor="amira",
        moment=MOMENT,
    )

    assert owed_before_write_offs(database, invoice) == 3000
    assert outstanding_for(database, invoice) == 3000


def test_a_void_bill_owes_nothing_in_either_reading(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    voided = replace(invoice, status="void")

    assert owed_before_write_offs(database, voided) == 0
    assert outstanding_for(database, voided) == 0
