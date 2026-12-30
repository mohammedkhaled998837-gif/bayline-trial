"""How an invoice is said on the console and in JSON.

One invoice, or the plan for one that has not been written yet, in the two forms
the CLI offers: a line a person reads and an object a program reads. Kept apart
from the command handlers so both forms of the same invoice are written once.
"""

from __future__ import annotations

from dataclasses import dataclass

from bayline.cli.commands.kit import day_text, money, repositories, table
from bayline.cli.render import dump
from bayline.domain.invoicing import Invoice
from bayline.domain.promises import Promise
from bayline.domain.refunds import Refund
from bayline.services.billing import outstanding_for
from bayline.services.invoice_planning import InvoicePlan
from bayline.store.db import Database


def plan_summary(plan: InvoicePlan, as_json: bool) -> str:
    """What a draft would contain, said the same way in both output modes."""

    if as_json:
        return dump(
            {
                "dry_run": True,
                "number": plan.number,
                "facility_id": plan.facility.id,
                "period_start": plan.period_start.isoformat(),
                "period_end": plan.period_end.isoformat(),
                "lines": [
                    {
                        "appointment_id": line.appointment_id,
                        "description": line.description,
                        "quantity_minutes": line.quantity_minutes,
                        "unit_rate_cents": line.unit_rate_cents,
                        "amount_cents": line.amount_cents,
                    }
                    for line in plan.lines
                ],
                "subtotal_cents": plan.subtotal_cents,
                "tax_cents": plan.tax_cents,
                "total_cents": plan.total_cents,
                "limit_cents": plan.limit_cents,
                "account_owed_cents": plan.account_owed_cents,
                "room_cents": plan.room_cents,
                "would_pass_limit": plan.would_pass_limit,
            }
        )
    rows = [
        (line.description, str(line.quantity_minutes), money(line.amount_cents))
        for line in plan.lines
    ]
    body = table(("DESCRIPTION", "MINUTES", "AMOUNT"), rows)
    verdict = _limit_verdict(plan)
    return (
        f"{body}\n"
        f"would draft {plan.number} for {money(plan.total_cents)} "
        f"({len(plan.lines)} line(s), nothing written)\n"
        f"{verdict}"
    )


def _limit_verdict(plan: InvoicePlan) -> str:
    """Whether issuing this draft would pass the ceiling the account carries."""

    room = plan.room_cents
    if room is None:
        return "the account carries no credit limit"
    if plan.would_pass_limit:
        return (
            f"issuing it would pass the {money(plan.limit_cents)} limit: the account owes "
            f"{money(plan.account_owed_cents)} and {money(room)} of room is left"
        )
    return f"inside the {money(plan.limit_cents)} limit, with {money(room)} of room left"


@dataclass(frozen=True, slots=True)
class Balance:
    """What an invoice still owes, and the three things that took it down."""

    credited_cents: int
    paid_cents: int
    refunded_cents: int
    outstanding_cents: int
    written_off_cents: int = 0


def balance(*, database: Database, invoice: Invoice) -> Balance:
    """The three money figures a person opening an invoice is looking for.

    Every one of them comes from the same rules the reports use - the credited
    and received totals from the repositories and what is left from
    ``services.billing.outstanding_for`` - so an invoice page and the aging
    report cannot quote different balances.
    """

    return Balance(
        credited_cents=repositories.credit_notes.credited_total_cents(database, invoice.id),
        paid_cents=repositories.payments.paid_total_cents(database, invoice.id),
        refunded_cents=repositories.refunds.refunded_total_cents(database, invoice.id),
        outstanding_cents=outstanding_for(database, invoice),
        written_off_cents=repositories.write_offs.written_off_total_cents(database, invoice.id),
    )


def summary(invoice: Invoice, as_json: bool, *, zone: str) -> str:
    """One invoice as a JSON object or as a single line for a person.

    The due date is read in the site's clock: an invoice due at half past one in the morning
    in Cairo is due on that day, not on the day before in UTC.
    """

    if as_json:
        return dump(payload(invoice))
    due = "" if invoice.due_at is None else f", due {day_text(invoice.due_at, zone)}"
    return f"invoice {invoice.number} is {invoice.status} for {money(invoice.total_cents)}{due}"


def payload(
    invoice: Invoice,
    *,
    figures: Balance | None = None,
    on_account_cents: int = 0,
    refunds: list[Refund] | None = None,
    promises: list[Promise] | None = None,
) -> dict[str, object]:
    """The JSON shape of an invoice, including its lines and what it still owes."""

    shape: dict[str, object] = {
        "carrier_on_account_cents": on_account_cents,
        "id": invoice.id,
        "number": invoice.number,
        "facility_id": invoice.facility_id,
        "carrier_id": invoice.carrier_id,
        "status": invoice.status,
        "period_start": invoice.period_start.isoformat(),
        "period_end": invoice.period_end.isoformat(),
        "issued_at": None if invoice.issued_at is None else invoice.issued_at.isoformat(),
        "due_at": None if invoice.due_at is None else invoice.due_at.isoformat(),
        "paid_at": None if invoice.paid_at is None else invoice.paid_at.isoformat(),
        "subtotal_cents": invoice.subtotal_cents,
        "tax_cents": invoice.tax_cents,
        "total_cents": invoice.total_cents,
        "lines": [
            {
                "position": line.position,
                "kind": line.kind,
                "description": line.description,
                "appointment_id": line.appointment_id,
                "quantity_minutes": line.quantity_minutes,
                "unit_rate_cents": line.unit_rate_cents,
                "amount_cents": line.amount_cents,
            }
            for line in invoice.lines
        ],
    }
    if figures is not None:
        shape["credited_cents"] = figures.credited_cents
        shape["paid_cents"] = figures.paid_cents
        shape["refunded_cents"] = figures.refunded_cents
        shape["outstanding_cents"] = figures.outstanding_cents
    if refunds is not None:
        # The invoice's own money going back out, one row per refund, so a call about
        # "what did you send us" is answered by the page the operator already has.
        shape["refunds"] = [
            {
                "id": refund.id,
                "amount_cents": refund.amount_cents,
                "reason": refund.reason,
                "refunded_at": refund.refunded_at.isoformat(),
            }
            for refund in refunds
        ]
    if promises is not None:
        # The days a carrier said it would pay: the balance is the same, but a call about
        # "when did you say" is answered by the page the operator already has.
        shape["promises"] = [
            {
                "id": promise.id,
                "amount_cents": promise.amount_cents,
                "promised_for": promise.promised_for.isoformat(),
                "state": promise.state,
                "note": promise.note,
            }
            for promise in promises
        ]
    return shape
