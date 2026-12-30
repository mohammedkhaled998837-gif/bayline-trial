"""Every site's money in one place.

An operator running more than one warehouse cannot answer "where do we stand
today?" from a per-facility report: the question is comparative, and it is asked
weekly, in a room, about all the sites at once. This is that row per site.
"""

from __future__ import annotations

from dataclasses import dataclass

from bayline.domain.facilities import Facility


@dataclass(frozen=True, slots=True)
class FacilityPosition:
    """One site's money and open work as of a moment."""

    facility: Facility
    open_invoices: int
    outstanding_cents: int
    overdue_cents: int
    oldest_days_late: int
    disputes_open: int
    trailers_on_site: int

    @property
    def is_clear(self) -> bool:
        """Whether the site has nothing owing and nothing disputed."""

        return self.outstanding_cents == 0 and self.disputes_open == 0
