"""The money rules, asked of the data instead of trusted.

Every screen computes what is owed from the same function, so the screens agree
with each other by construction. What that cannot catch is the data itself: a
receipt allocated twice by a migration, an invoice left open after it was covered,
money applied to an invoice that was taken back. This walks the stored rows and
reports every place they break a rule the product promises, so an operator can find
out before a carrier does.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from bayline.domain.credits import tax_share_cents
from bayline.domain.invoicing import (
    Invoice,
    charged,
    settled_cents,
)
from bayline.services.billing import outstanding_for, owed_before_write_offs
from bayline.services.drift import drift_rows
from bayline.services.integrity_codes import (
    ALLOCATION_ACROSS_CARRIERS,
    ALLOCATION_ACROSS_FACILITIES,
    ALLOCATION_ON_A_CLOSED_INVOICE,
    COVERED_INVOICE_STILL_OPEN,
    CREDIT_TAX_MISMATCH,
    CREDITS_BEYOND_TOTAL,
    INVOICE_OVER_SETTLED,
    INVOICE_TOTAL_MISMATCH,
    MONEY_CODES,
    OVER_ALLOCATED_RECEIPT,
    PAID_INVOICE_STILL_OWES,
    RECEIPT_ON_A_CLOSED_INVOICE,
    RECEIPT_ON_ANOTHER_CARRIERS_INVOICE,
    REFUND_BEFORE_THE_RECEIPT,
    REFUND_BEYOND_HELD,
    REFUND_ON_A_CLOSED_INVOICE,
    STATEMENT_DRIFT,
    WRITE_OFF_AFTER_VOID,
    WRITE_OFF_BEYOND_THE_BALANCE,
)
from bayline.services.integrity_credit import credit_limit_drift
from bayline.services.integrity_promises import (
    promises_after_void,
    promises_beyond_the_balance,
    promises_kept_without_the_money,
    promises_open_twice,
)
from bayline.services.integrity_refunds import (
    _credits_after_void,
    _refunds_beyond_receipts,
    _refunds_from_another_account,
    _refunds_without_a_source,
)
from bayline.services.integrity_types import MoneyProblem
from bayline.store import repositories
from bayline.store.db import Database

# The two surfaces are compared over everything that has happened, so the window has
# to start before the first movement and end after the last one.
ALL_TIME_START = datetime(1970, 1, 1, tzinfo=timezone.utc)
ALL_TIME_END = datetime(2100, 1, 1, tzinfo=timezone.utc)


def check_money(database: Database) -> list[MoneyProblem]:
    """Every stored row that makes the books say something impossible."""

    problems: list[MoneyProblem] = []
    problems.extend(_over_allocated_receipts(database))
    problems.extend(_allocations_on_closed_invoices(database))
    problems.extend(_receipts_on_closed_invoices(database))
    problems.extend(_refunds_beyond_receipts(database))
    problems.extend(_refunds_on_closed_invoices(database))
    problems.extend(_allocations_across_carriers(database))
    problems.extend(_allocations_across_facilities(database))
    problems.extend(_receipts_on_another_carriers_invoice(database))
    problems.extend(_refunds_beyond_held(database))
    problems.extend(_credits_after_void(database))
    problems.extend(_refunds_without_a_source(database))
    problems.extend(_refunds_from_another_account(database))
    problems.extend(_credits_with_wrong_tax(database))
    problems.extend(_credits_beyond_total(database))
    problems.extend(_invoice_totals(database))
    problems.extend(_refunds_before_their_receipt(database))
    problems.extend(_write_offs_beyond_the_balance(database))
    problems.extend(_write_offs_after_void(database))
    problems.extend(promises_after_void(database))
    problems.extend(promises_beyond_the_balance(database))
    problems.extend(promises_open_twice(database))
    problems.extend(promises_kept_without_the_money(database))
    for invoice in repositories.invoices.list_issued(database) + _settled(database):
        problems.extend(_invoice_problems(database, invoice))
    problems.extend(_statement_drift(database))
    problems.extend(credit_limit_drift(database))
    return problems


@dataclass(frozen=True, slots=True)
class FindingCount:
    """How many findings one code produced, in the order the checks run."""

    code: str
    count: int


def summarise(problems: list[MoneyProblem]) -> list[FindingCount]:
    """Count the findings per code, in the order the checks run.

    A check that finds forty rows is one problem seen forty times, so the shape of the answer
    matters more than the list: the summary says which rule broke and how often, and the order
    is the order of the checks rather than the alphabet, because the first rule is usually the
    cause of the rest.
    """

    counts: dict[str, int] = {}
    for problem in problems:
        counts[problem.code] = counts.get(problem.code, 0) + 1
    ordered = [code for code in MONEY_CODES if code in counts]
    return [FindingCount(code=code, count=counts[code]) for code in ordered]


def _statement_drift(database: Database) -> list[MoneyProblem]:
    """The statement and the invoice pages must end on the same number.

    The statement is what a carrier is sent and the invoice page is what an operator reads;
    both answer "what does this account owe", so a difference is a bug the carrier would find
    first. The comparison is `services.drift`, the same one `report drift` prints.
    """

    return [
        MoneyProblem(
            code=STATEMENT_DRIFT,
            subject=row.carrier_id,
            detail=(
                f"statement closes at {row.statement_cents} cents "
                f"and the invoices owe {row.invoices_cents}"
            ),
        )
        for row in drift_rows(database)
        if row.statement_cents != row.invoices_cents
    ]


def _settled(database: Database) -> list[Invoice]:
    """Every paid invoice, which the issued list does not include."""

    return [
        invoice
        for facility in repositories.facilities.list_all(database)
        for invoice in repositories.invoices.list_for_facility(database, facility.id, status="paid")
    ]


def _over_allocated_receipts(database: Database) -> list[MoneyProblem]:
    rows = database.query_all(
        "SELECT payment_id, SUM(amount_cents) AS allocated FROM payment_allocations "
        "GROUP BY payment_id"
    )
    problems: list[MoneyProblem] = []
    for row in rows:
        receipt = repositories.payments.get(database, row["payment_id"])
        allocated = int(row["allocated"])
        if allocated > receipt.amount_cents:
            problems.append(
                MoneyProblem(
                    code=OVER_ALLOCATED_RECEIPT,
                    subject=receipt.id,
                    detail=f"{allocated} cents applied to a receipt of {receipt.amount_cents}",
                )
            )
    return problems


def _receipts_on_closed_invoices(database: Database) -> list[MoneyProblem]:
    """Money whose own header names an invoice that was taken back or never issued."""

    rows = database.query_all("SELECT id, invoice_id FROM payments WHERE invoice_id IS NOT NULL")
    problems: list[MoneyProblem] = []
    for row in rows:
        invoice = repositories.invoices.get(database, row["invoice_id"])
        if not charged(invoice):
            problems.append(
                MoneyProblem(
                    code=RECEIPT_ON_A_CLOSED_INVOICE,
                    subject=row["id"],
                    detail=(
                        f"receipt {row['id']} names invoice {invoice.number}, "
                        f"which is {invoice.status}"
                    ),
                )
            )
    return problems


def _refunds_on_closed_invoices(database: Database) -> list[MoneyProblem]:
    """Money sent back against an invoice that was taken back or never issued."""

    rows = database.query_all("SELECT id, invoice_id FROM refunds WHERE invoice_id IS NOT NULL")
    problems: list[MoneyProblem] = []
    for row in rows:
        invoice = repositories.invoices.get(database, row["invoice_id"])
        if not charged(invoice):
            problems.append(
                MoneyProblem(
                    code=REFUND_ON_A_CLOSED_INVOICE,
                    subject=row["id"],
                    detail=(
                        f"refund {row['id']} names invoice {invoice.number}, "
                        f"which is {invoice.status}"
                    ),
                )
            )
    return problems


def _allocations_across_carriers(database: Database) -> list[MoneyProblem]:
    """A receipt from one carrier applied to another carrier's invoice."""

    rows = database.query_all(
        "SELECT payment_allocations.id AS id, payments.carrier_id AS paid_by, "
        "invoices.carrier_id AS billed_to, invoices.number AS number "
        "FROM payment_allocations "
        "JOIN payments ON payments.id = payment_allocations.payment_id "
        "JOIN invoices ON invoices.id = payment_allocations.invoice_id "
        "WHERE payments.carrier_id != invoices.carrier_id"
    )
    return [
        MoneyProblem(
            code=ALLOCATION_ACROSS_CARRIERS,
            subject=row["id"],
            detail=(
                f"a receipt from {row['paid_by']} is applied to invoice "
                f"{row['number']}, which belongs to {row['billed_to']}"
            ),
        )
        for row in rows
    ]


def _allocations_across_facilities(database: Database) -> list[MoneyProblem]:
    """Money received at one site applied to another site's invoice.

    The commands refuse it: two sites settle their own accounts, and a cheque that
    arrives at one of them does not pay the other's bill.
    """

    rows = database.query_all(
        "SELECT payment_allocations.id, payments.facility_id AS arrived_at, "
        "invoices.facility_id AS billed_at, invoices.number "
        "FROM payment_allocations "
        "JOIN payments ON payments.id = payment_allocations.payment_id "
        "JOIN invoices ON invoices.id = payment_allocations.invoice_id "
        "WHERE payments.facility_id <> invoices.facility_id"
    )
    return [
        MoneyProblem(
            code=ALLOCATION_ACROSS_FACILITIES,
            subject=row["id"],
            detail=(
                f"money received at {row['arrived_at']} is applied to invoice "
                f"{row['number']}, billed at {row['billed_at']}"
            ),
        )
        for row in rows
    ]


def _receipts_on_another_carriers_invoice(database: Database) -> list[MoneyProblem]:
    """A receipt recorded against an invoice the payer does not owe.

    The commands refuse it, but a receipt that arrived before the rule existed can
    still be stored, and it would show one carrier's money on another carrier's
    bill.
    """

    rows = database.query_all(
        "SELECT p.id, p.carrier_id, p.invoice_id, i.carrier_id AS invoice_carrier, i.number "
        "FROM payments p JOIN invoices i ON i.id = p.invoice_id "
        "WHERE p.carrier_id <> i.carrier_id"
    )
    return [
        MoneyProblem(
            code=RECEIPT_ON_ANOTHER_CARRIERS_INVOICE,
            subject=row["id"],
            detail=(
                f"receipt from carrier {row['carrier_id']} sits on invoice {row['number']}, "
                f"which belongs to {row['invoice_carrier']}"
            ),
        )
        for row in rows
    ]


def _write_offs_after_void(database: Database) -> list[MoneyProblem]:
    """A write-off on an invoice that was taken back.

    A void invoice was never charged, so there is no receivable to give up on: the row is
    either a backfill that skipped the rule or a void that ran after the write-off, and
    either way the month's loss is overstated by what it names.
    """

    problems: list[MoneyProblem] = []
    for facility in repositories.facilities.list_all(database):
        for invoice in repositories.invoices.list_for_facility(database, facility.id):
            if invoice.status != "void":
                continue
            written_off = repositories.write_offs.written_off_total_cents(database, invoice.id)
            if not written_off:
                continue
            problems.append(
                MoneyProblem(
                    code=WRITE_OFF_AFTER_VOID,
                    subject=invoice.id,
                    detail=(
                        f"invoice {invoice.number} is void and carries {written_off} cents "
                        "written off"
                    ),
                )
            )
    return problems


def _write_offs_beyond_the_balance(database: Database) -> list[MoneyProblem]:
    """An invoice written off for more than it ever owed.

    ``invoice write-off`` refuses the row that would do this, so a stored one is a backfill
    that skipped the rule. It matters because the balance is a subtraction: writing off more
    than was owed hides money that is still owed on another bill, or invents a loss.
    """

    problems: list[MoneyProblem] = []
    for facility in repositories.facilities.list_all(database):
        for invoice in repositories.invoices.list_for_facility(database, facility.id):
            written_off = repositories.write_offs.written_off_total_cents(database, invoice.id)
            if not written_off:
                continue
            owed_before = owed_before_write_offs(database, invoice)
            if written_off <= owed_before:
                continue
            problems.append(
                MoneyProblem(
                    code=WRITE_OFF_BEYOND_THE_BALANCE,
                    subject=invoice.id,
                    detail=(
                        f"invoice {invoice.number} owes {owed_before} before write-offs and "
                        f"carries {written_off} written off"
                    ),
                )
            )
    return problems


def _refunds_before_their_receipt(database: Database) -> list[MoneyProblem]:
    """Money sent back before it arrived.

    A refund of a receipt's money on account is dated by the day it went back, and the cash
    report reads that date: money leaving before it landed turns a month's cash negative in a
    way no statement can explain. Both refund paths date by ``domain.refunds.sent_back_on``
    now, so a row like this is a backfill that skipped the rule.
    """

    problems: list[MoneyProblem] = []
    for facility in repositories.facilities.list_all(database):
        for refund in repositories.refunds.list_for_facility(database, facility.id):
            if refund.payment_id is None:
                continue
            receipt = repositories.payments.get(database, refund.payment_id)
            if refund.refunded_at >= receipt.received_at:
                continue
            problems.append(
                MoneyProblem(
                    code=REFUND_BEFORE_THE_RECEIPT,
                    subject=refund.id,
                    detail=(
                        f"refund of {refund.amount_cents} cents went back on "
                        f"{refund.refunded_at.isoformat()}, before the receipt it returns "
                        f"arrived on {receipt.received_at.isoformat()}"
                    ),
                )
            )
    return problems


def _refunds_beyond_held(database: Database) -> list[MoneyProblem]:
    """Money sent back from a receipt that also paid invoices: it went out twice.

    A refund names a receipt when it returns money that reached no invoice. What is
    left of that receipt is its amount less what it was applied by and less what
    already went back, so a refund that pushes the total past the receipt is money
    the site never had.
    """

    rows = database.query_all(
        "SELECT DISTINCT payment_id FROM refunds WHERE payment_id IS NOT NULL"
    )
    problems: list[MoneyProblem] = []
    for row in rows:
        receipt = repositories.payments.get(database, row["payment_id"])
        refunded = repositories.refunds.refunded_from_receipt_cents(database, receipt.id)
        applied = repositories.payment_allocations.allocated_total_cents(database, receipt.id)
        if refunded + applied > receipt.amount_cents:
            problems.append(
                MoneyProblem(
                    code=REFUND_BEYOND_HELD,
                    subject=receipt.id,
                    detail=(
                        f"{refunded} cents refunded and {applied} cents applied from a "
                        f"receipt of {receipt.amount_cents} cents"
                    ),
                )
            )
    return problems


def _invoice_totals(database: Database) -> list[MoneyProblem]:
    """An invoice whose own arithmetic does not add up.

    The total is written from the subtotal and the tax when the invoice is built, and every
    balance rule reads it: what is owed, what a credit may take back, what the aging report
    puts in a band. A stored total that is not the two parts added is a bill that prints one
    number and demands another. No command writes that, so it is the shape a hand repair
    leaves, and it is a finding rather than a warning.
    """

    problems: list[MoneyProblem] = []
    for facility in repositories.facilities.list_all(database):
        for invoice in repositories.invoices.list_for_facility(database, facility.id):
            if invoice.total_cents == invoice.subtotal_cents + invoice.tax_cents:
                continue
            problems.append(
                MoneyProblem(
                    code=INVOICE_TOTAL_MISMATCH,
                    subject=invoice.id,
                    detail=(
                        f"invoice {invoice.number} says {invoice.total_cents} in total, from "
                        f"{invoice.subtotal_cents} of charges and {invoice.tax_cents} of tax"
                    ),
                )
            )
    return problems


def _credits_beyond_total(database: Database) -> list[MoneyProblem]:
    """Credit notes on one invoice that add up to more than it was ever billed for.

    `credit add` refuses a note that would take an invoice below zero, so no command writes
    this: it is the shape a backfill leaves, or two offices crediting the same bill. The
    invoice then owes nothing and the extra money has nowhere to sit, which is why it is a
    finding and not a warning.

    What was written off is not there to credit: the site already stopped carrying that part
    of the bill, so the ceiling is the total less the write-offs.
    """

    problems: list[MoneyProblem] = []
    for facility in repositories.facilities.list_all(database):
        for invoice in repositories.invoices.list_for_facility(database, facility.id):
            credited = repositories.credit_notes.credited_total_cents(database, invoice.id)
            written_off = repositories.write_offs.written_off_total_cents(database, invoice.id)
            ceiling = invoice.total_cents - written_off
            if credited <= ceiling:
                continue
            problems.append(
                MoneyProblem(
                    code=CREDITS_BEYOND_TOTAL,
                    subject=invoice.id,
                    detail=(
                        f"invoice {invoice.number} was billed {invoice.total_cents}, "
                        f"{written_off} of it written off, and carries {credited} of credit notes"
                    ),
                )
            )
    return problems


def _credits_with_wrong_tax(database: Database) -> list[MoneyProblem]:
    """A credit note whose stored tax is not the share its invoice carries.

    `credit add` splits the amount with `domain.credits.tax_share_cents`, so a note it
    wrote always carries the invoice's own proportion of tax. A note that does not was
    written some other way, and it breaks the one thing a credit has to do: take the tax
    back at the rate it was charged. The note's own date and reason are untouched, so
    this is the only place the disagreement shows.
    """

    invoices = {
        invoice.id: invoice
        for facility in repositories.facilities.list_all(database)
        for invoice in repositories.invoices.list_for_facility(database, facility.id)
    }
    problems: list[MoneyProblem] = []
    for facility in repositories.facilities.list_all(database):
        for note in repositories.credit_notes.list_for_facility(database, facility.id):
            invoice = invoices.get(note.invoice_id)
            if invoice is None:
                continue
            expected = tax_share_cents(invoice, note.amount_cents)
            if note.tax_cents == expected:
                continue
            problems.append(
                MoneyProblem(
                    code=CREDIT_TAX_MISMATCH,
                    subject=note.id,
                    detail=(
                        f"credit note {note.number} carries {note.tax_cents} of tax on "
                        f"{note.amount_cents}, but invoice {invoice.number} charges tax at "
                        f"{expected} on that amount"
                    ),
                )
            )
    return problems


def _allocations_on_closed_invoices(database: Database) -> list[MoneyProblem]:
    rows = database.query_all("SELECT DISTINCT invoice_id FROM payment_allocations")
    problems: list[MoneyProblem] = []
    for row in rows:
        invoice = repositories.invoices.get(database, row["invoice_id"])
        if not charged(invoice):
            problems.append(
                MoneyProblem(
                    code=ALLOCATION_ON_A_CLOSED_INVOICE,
                    subject=invoice.id,
                    detail=f"invoice {invoice.number} is {invoice.status} and carries money",
                )
            )
    return problems


def _invoice_problems(database: Database, invoice: Invoice) -> list[MoneyProblem]:
    credited = repositories.credit_notes.credited_total_cents(database, invoice.id)
    paid = repositories.payments.paid_total_cents(database, invoice.id)
    owed = outstanding_for(database, invoice)
    problems: list[MoneyProblem] = []
    settled = settled_cents(invoice, credited_cents=credited, paid_cents=paid)
    if settled > invoice.total_cents:
        problems.append(
            MoneyProblem(
                code=INVOICE_OVER_SETTLED,
                subject=invoice.id,
                detail=(f"{settled} cents settled against a total of {invoice.total_cents}"),
            )
        )
    if invoice.status == "paid" and owed:
        problems.append(
            MoneyProblem(
                code=PAID_INVOICE_STILL_OWES,
                subject=invoice.id,
                detail=f"{owed} cents outstanding on an invoice marked paid",
            )
        )
    written_off = repositories.write_offs.written_off_total_cents(database, invoice.id)
    if invoice.status == "issued" and owed == 0 and written_off == 0:
        # An invoice the site wrote off stays issued with nothing owed on purpose: it was
        # billed, and closing it as paid would report money that never arrived.
        problems.append(
            MoneyProblem(
                code=COVERED_INVOICE_STILL_OPEN,
                subject=invoice.id,
                detail="nothing outstanding on an invoice still marked issued",
            )
        )
    return problems
