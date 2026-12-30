"""The week in one page: where the money stands and what moved.

An operator does not read six reports on Monday morning. They want one page that
says what every site is owed, who is late, what was billed and collected in the
last seven days, and which disputes are still waiting on somebody. This is the
shape of that page; the rendering lives with the other documents.
"""

from __future__ import annotations

from dataclasses import dataclass

from bayline.domain.portfolio import FacilityPosition


@dataclass(frozen=True, slots=True)
class CarrierOverdue:
    """One carrier's late money across the sites the digest covers."""

    code: str
    name: str
    invoices: int
    overdue_cents: int
    oldest_days_late: int


@dataclass(frozen=True, slots=True)
class CarrierOverLimit:
    """One account that owes more than the site agreed to carry for it."""

    code: str
    name: str
    limit_cents: int
    owed_cents: int

    @property
    def past_by_cents(self) -> int:
        """How far past the ceiling the account is, always a positive number."""

        return self.owed_cents - self.limit_cents


@dataclass(frozen=True, slots=True)
class WeekMovement:
    """What the week billed, credited and collected."""

    invoices_issued: int
    billed_cents: int
    credited_cents: int
    collected_cents: int
    refunded_cents: int
    written_off_cents: int = 0

    @property
    def net_cents(self) -> int:
        """What the week added to what carriers owe.

        Money that went back out is added: it did not stay collected, so the week
        that sent it back did not reduce what carriers owe by that much. A write-off is
        taken off like a credit: the site stopped carrying that debt, so the week owes
        that much less.
        """

        return (
            self.billed_cents
            - self.credited_cents
            - self.written_off_cents
            - self.collected_cents
            + self.refunded_cents
        )


@dataclass(frozen=True, slots=True)
class Digest:
    """Everything the weekly page prints."""

    sites: tuple[FacilityPosition, ...]
    late_carriers: tuple[CarrierOverdue, ...]
    movement: WeekMovement
    disputes_open: int
    oldest_dispute_days: int
    # Money carriers have already paid that no invoice used. It is not part of what
    # they owe, so it is reported beside it: the two together are what the account
    # actually holds.
    held_cents: int = 0
    # What carriers promised to pay in the week ahead. It is neither late nor paid, so it
    # sits beside the overdue figure rather than inside it.
    promised_cents: int = 0
    # How many calls the worklist holds for the day the digest is read on: broken promises,
    # disputes blocking a bill and bills that are simply late, counted once each.
    calls_today: int = 0
    # The accounts already past what the site agreed to carry. The Monday page names them
    # because a ceiling that is only checked when a bill is issued is discovered too late:
    # the carrier is over it for a whole week before anybody reads the credit report.
    over_limit: tuple[CarrierOverLimit, ...] = ()

    @property
    def outstanding_cents(self) -> int:
        """What every site is still owed."""

        return sum(site.outstanding_cents for site in self.sites)

    @property
    def overdue_cents(self) -> int:
        """How much of that is past its due date."""

        return sum(site.overdue_cents for site in self.sites)

    @property
    def over_limit_cents(self) -> int:
        """How far past their ceilings the over-limit accounts are, added up."""

        return sum(account.past_by_cents for account in self.over_limit)

    @property
    def trailers_on_site(self) -> int:
        """Trailers the sites are holding right now."""

        return sum(site.trailers_on_site for site in self.sites)
