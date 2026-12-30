"""A point-in-time snapshot of what a site is carrying.

The snapshot is what an operator or a dashboard asks for in one call: how much
is registered, how much is booked, what is standing in the yard, and what money
is outstanding. It is deliberately read-only and cheap: every number comes from
a grouped query, never from loading rows into Python to count them.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SiteMetrics:
    """Counts that describe one site right now."""

    facilities: int
    doors_active: int
    doors_out_of_service: int
    carriers_active: int
    carriers_inactive: int
    contracts_active: int
    appointments_booked: int
    appointments_completed: int
    trailers_on_site: int
    invoices_draft: int
    invoices_issued: int
    outstanding_cents: int
    disputes_open: int

    def to_payload(self) -> dict[str, object]:
        """The snapshot as the grouped JSON a dashboard reads."""

        return {
            "facilities": self.facilities,
            "doors": {
                "active": self.doors_active,
                "out_of_service": self.doors_out_of_service,
            },
            "carriers": {
                "active": self.carriers_active,
                "inactive": self.carriers_inactive,
            },
            "contracts_active": self.contracts_active,
            "appointments": {
                "booked": self.appointments_booked,
                "completed": self.appointments_completed,
            },
            "trailers_on_site": self.trailers_on_site,
            "invoices": {
                "draft": self.invoices_draft,
                "issued": self.invoices_issued,
            },
            "outstanding_cents": self.outstanding_cents,
            "disputes_open": self.disputes_open,
        }

    def rows(self) -> list[tuple[str, str]]:
        """Flat label/value pairs for a table renderer."""

        return [
            ("facilities", str(self.facilities)),
            ("doors active", str(self.doors_active)),
            ("doors out of service", str(self.doors_out_of_service)),
            ("carriers active", str(self.carriers_active)),
            ("carriers inactive", str(self.carriers_inactive)),
            ("contracts active", str(self.contracts_active)),
            ("appointments booked", str(self.appointments_booked)),
            ("appointments completed", str(self.appointments_completed)),
            ("trailers on site", str(self.trailers_on_site)),
            ("invoices draft", str(self.invoices_draft)),
            ("invoices issued", str(self.invoices_issued)),
            ("outstanding cents", str(self.outstanding_cents)),
            ("disputes open", str(self.disputes_open)),
        ]
