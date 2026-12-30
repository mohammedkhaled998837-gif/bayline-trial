"""Prometheus exposition of the site snapshot.

A site that already scrapes node_exporter should not need a second exporter to
watch Bayline. `bayline metrics --prometheus` writes the text exposition format,
so a cron entry and node_exporter's textfile collector are enough:

    */5 * * * * bayline metrics --prometheus \\
        > /var/lib/node_exporter/textfile/bayline.prom

The file is written whole on every run, so a scrape never sees a half-written
sample: the collector reads what the last run left behind.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from bayline.domain.metrics import SiteMetrics

CONTENT_TYPE = "text/plain; version=0.0.4"


@dataclass(frozen=True, slots=True)
class Gauge:
    """One unlabelled gauge in the exposition."""

    name: str
    help: str
    value: Callable[[SiteMetrics], int]


def gauges() -> Sequence[Gauge]:
    """The families this product exposes, in a stable order."""

    return (
        Gauge("bayline_facilities", "Registered facilities.", lambda m: m.facilities),
        Gauge("bayline_doors", "Doors by state.", lambda m: m.doors_active),
        Gauge(
            "bayline_doors_out_of_service",
            "Doors currently out of service.",
            lambda m: m.doors_out_of_service,
        ),
        Gauge("bayline_carriers_active", "Carriers open for booking.", lambda m: m.carriers_active),
        Gauge(
            "bayline_carriers_inactive", "Carriers no longer booked.", lambda m: m.carriers_inactive
        ),
        Gauge("bayline_contracts_active", "Contracts in force.", lambda m: m.contracts_active),
        Gauge(
            "bayline_appointments_booked",
            "Appointments that have not finished.",
            lambda m: m.appointments_booked,
        ),
        Gauge(
            "bayline_appointments_completed",
            "Appointments that reached the door.",
            lambda m: m.appointments_completed,
        ),
        Gauge("bayline_trailers_on_site", "Trailers in the yard.", lambda m: m.trailers_on_site),
        Gauge("bayline_invoices_draft", "Invoices not yet issued.", lambda m: m.invoices_draft),
        Gauge(
            "bayline_invoices_issued", "Invoices waiting to be paid.", lambda m: m.invoices_issued
        ),
        Gauge(
            "bayline_outstanding_cents",
            "Money outstanding on issued invoices, in cents.",
            lambda m: m.outstanding_cents,
        ),
        Gauge(
            "bayline_disputes_open", "Disputes waiting on a decision.", lambda m: m.disputes_open
        ),
    )


def exposition(snapshot: SiteMetrics) -> str:
    """Render the snapshot as Prometheus text."""

    lines: list[str] = []
    for gauge in gauges():
        lines.append(f"# HELP {gauge.name} {gauge.help}")
        lines.append(f"# TYPE {gauge.name} gauge")
        lines.append(f"{gauge.name} {gauge.value(snapshot)}")
    return "\n".join(lines) + "\n"
