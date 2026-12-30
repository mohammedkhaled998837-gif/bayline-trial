"""The promise rules, asked of the stored rows instead of trusted.

A promise is checked against the bill when it is recorded, so a stored row that breaks the
rule is a backfill that skipped the check, or a void that ran after the promise was made.
Both matter for the same reason: the collector leaves the account alone until the promised
day, so a promise the books cannot honour keeps a debt out of sight.
"""

from __future__ import annotations

from bayline.services.integrity_codes import (
    PROMISE_AFTER_VOID,
    PROMISE_BEYOND_THE_BALANCE,
    PROMISE_KEPT_WITHOUT_THE_MONEY,
    PROMISE_OPEN_TWICE,
)
from bayline.services.integrity_types import MoneyProblem
from bayline.store import repositories
from bayline.store.db import Database


def promises_after_void(database: Database) -> list[MoneyProblem]:
    """A promise to pay a bill that was taken back.

    A void invoice was never charged, so there is nothing for a carrier to promise against:
    the row is either a backfill that skipped the rule or a void that ran after it.
    """

    problems: list[MoneyProblem] = []
    for facility in repositories.facilities.list_all(database):
        for invoice in repositories.invoices.list_for_facility(database, facility.id):
            if invoice.status != "void":
                continue
            open_promises = [
                row
                for row in repositories.promises.list_for_invoice(database, invoice.id)
                if row.state == "open"
            ]
            if not open_promises:
                continue
            problems.append(
                MoneyProblem(
                    code=PROMISE_AFTER_VOID,
                    subject=invoice.id,
                    detail=(
                        f"invoice {invoice.number} is void and carries {len(open_promises)} "
                        "open promise(s)"
                    ),
                )
            )
    return problems


def promises_beyond_the_balance(database: Database) -> list[MoneyProblem]:
    """Promises that add up to more than the invoice was ever billed.

    ``invoice promise`` refuses a promise above what the bill owes when it is recorded, and a
    bill can shrink afterwards - a credit, a receipt, a write-off - so the live balance is not
    the test: a carrier paying early on a promise is the promise working, not a finding. What
    no flow produces is a promise bigger than the bill itself, which is how a debt gets chased
    twice or not at all.
    """

    problems: list[MoneyProblem] = []
    for facility in repositories.facilities.list_all(database):
        for invoice in repositories.invoices.list_for_facility(database, facility.id):
            promised = sum(
                row.amount_cents
                for row in repositories.promises.list_for_invoice(database, invoice.id)
                if row.state == "open"
            )
            if not promised:
                continue
            if promised <= invoice.total_cents:
                continue
            problems.append(
                MoneyProblem(
                    code=PROMISE_BEYOND_THE_BALANCE,
                    subject=invoice.id,
                    detail=(
                        f"invoice {invoice.number} was billed {invoice.total_cents} and has "
                        f"{promised} promised on open promises"
                    ),
                )
            )
    return problems


def promises_open_twice(database: Database) -> list[MoneyProblem]:
    """A bill the site is waiting on two days for.

    ``invoice promise`` refuses the second open promise, so a stored pair is a backfill that
    skipped the rule. It matters because the two days are not the same day: the collector
    picks one, and the carrier was told the other.
    """

    problems: list[MoneyProblem] = []
    for facility in repositories.facilities.list_all(database):
        for invoice in repositories.invoices.list_for_facility(database, facility.id):
            waiting = [
                row
                for row in repositories.promises.list_for_invoice(database, invoice.id)
                if row.state == "open"
            ]
            if len(waiting) < 2:
                continue
            days = ", ".join(row.promised_for.isoformat() for row in waiting)
            problems.append(
                MoneyProblem(
                    code=PROMISE_OPEN_TWICE,
                    subject=invoice.id,
                    detail=f"invoice {invoice.number} is waited on for {days}",
                )
            )
    return problems


def promises_kept_without_the_money(database: Database) -> list[MoneyProblem]:
    """A promise marked kept on a bill that has received nothing.

    ``invoice promise-keep`` says the carrier paid on the day it named. A bill with no receipt
    applied to it has had no money arrive, so the promise was closed against a payment that
    was recorded somewhere else, or against none at all - either way the site now believes a
    debt was paid on a day it was not, and the account is chased later than it should be.
    """

    problems: list[MoneyProblem] = []
    for facility in repositories.facilities.list_all(database):
        for invoice in repositories.invoices.list_for_facility(database, facility.id):
            kept = [
                row
                for row in repositories.promises.list_for_invoice(database, invoice.id)
                if row.state == "kept"
            ]
            if not kept:
                continue
            if repositories.payments.paid_total_cents(database, invoice.id) > 0:
                continue
            problems.append(
                MoneyProblem(
                    code=PROMISE_KEPT_WITHOUT_THE_MONEY,
                    subject=invoice.id,
                    detail=(
                        f"invoice {invoice.number} has {len(kept)} promise(s) marked kept and "
                        "no receipt applied to it"
                    ),
                )
            )
    return problems
