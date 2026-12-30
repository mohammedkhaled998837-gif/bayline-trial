"""The scorecard, due and dispute cuts, as files a carrier can be sent.

One row per carrier, per month or per quarter, written from the same rows the pages print.
"""

from __future__ import annotations

from datetime import date

from bayline.domain.carrier_scorecards import CarrierScorecard
from bayline.domain.disputes import DisputeMonth
from bayline.domain.exchange import write_csv
from bayline.domain.reports_billing import (
    CreditRow,
    LineKindTotal,
    TaxMonth,
    TaxSlice,
    UnbilledVisit,
)
from bayline.domain.reports_money import (
    InvoiceCarrier,
)
from bayline.domain.reports_money_due import (
    DueCarrier,
)

UNBILLED_HEADERS = ("trailer_number", "carrier_code", "departure_at", "dwell_minutes")
LINE_KIND_HEADERS = ("kind", "lines", "minutes", "amount_cents")


def export_unbilled(rows: list[UnbilledVisit]) -> str:
    """Stays nobody billed, as CSV, one row per stay."""

    return write_csv(
        UNBILLED_HEADERS,
        [
            {
                "trailer_number": row.trailer_number,
                "carrier_code": row.carrier_code,
                "departure_at": row.departure_at.isoformat(),
                "dwell_minutes": row.dwell_minutes,
            }
            for row in rows
        ],
    )


def export_line_mix(rows: list[LineKindTotal]) -> str:
    """What each kind of invoice line billed, as CSV, one row per kind."""

    return write_csv(
        LINE_KIND_HEADERS,
        [
            {
                "kind": row.kind,
                "lines": row.lines,
                "minutes": row.minutes,
                "amount_cents": row.amount_cents,
            }
            for row in rows
        ],
    )


TAX_HEADERS = ("invoices", "subtotal_cents", "tax_cents", "credited_tax_cents", "net_tax_cents")
CREDIT_HEADERS = (
    "number",
    "carrier_code",
    "invoice_number",
    "raised_at",
    "amount_cents",
    "tax_cents",
    "reason",
    "reversed_at",
)


def export_tax(found: TaxSlice) -> str:
    """The tax billed in a period, as a one-row CSV for the accountant."""

    return write_csv(
        TAX_HEADERS,
        [
            {
                "invoices": found.invoices,
                "subtotal_cents": found.subtotal_cents,
                "tax_cents": found.tax_cents,
                "credited_tax_cents": found.credited_tax_cents,
                "net_tax_cents": found.net_tax_cents,
            }
        ],
    )


def export_credits(rows: list[CreditRow]) -> str:
    """Credit notes raised in a period, as CSV, one row per note."""

    return write_csv(
        CREDIT_HEADERS,
        [
            {
                "number": row.number,
                "carrier_code": row.carrier_code,
                "invoice_number": row.invoice_number,
                "raised_at": row.raised_at.isoformat(),
                "amount_cents": row.amount_cents,
                "tax_cents": row.tax_cents,
                "reason": row.reason,
                "reversed_at": "" if row.reversed_at is None else row.reversed_at.isoformat(),
            }
            for row in rows
        ],
    )


SCORECARD_HEADERS = (
    "carrier_id",
    "booked",
    "completed",
    "cancelled",
    "no_shows",
    "open_bookings",
    "arrivals",
    "late_arrivals",
    "lateness_minutes",
    "completion_basis_points",
)


SCORECARD_MONTH_HEADERS = ("month_start", *SCORECARD_HEADERS)


def export_scorecard_months(rows: list[tuple[date, CarrierScorecard]]) -> str:
    """The scorecard month by month as CSV, with the month each row was scored in.

    The months come from the same rows and the same scoring the single window uses, so a
    spreadsheet that adds the months up lands on the window total.
    """

    return write_csv(
        SCORECARD_MONTH_HEADERS,
        [
            {
                "month_start": month.isoformat(),
                "carrier_id": row.carrier_id,
                "booked": row.booked,
                "completed": row.completed,
                "cancelled": row.cancelled,
                "no_shows": row.no_shows,
                "open_bookings": row.open_bookings,
                "arrivals": row.arrivals,
                "late_arrivals": row.late_arrivals,
                "lateness_minutes": row.lateness_minutes,
                "completion_basis_points": row.completion_basis_points,
            }
            for month, row in rows
        ],
    )


def export_scorecard(rows: list[CarrierScorecard]) -> str:
    """How each carrier used its booked windows as CSV, with the kept share in basis points.

    The kept share travels as basis points rather than a printed percentage, so a spreadsheet
    can sort on it without reading a formatted string; the page and the table print the same
    figure the way a person reads it.
    """

    return write_csv(
        SCORECARD_HEADERS,
        [
            {
                "carrier_id": row.carrier_id,
                "booked": row.booked,
                "completed": row.completed,
                "cancelled": row.cancelled,
                "no_shows": row.no_shows,
                "open_bookings": row.open_bookings,
                "arrivals": row.arrivals,
                "late_arrivals": row.late_arrivals,
                "lateness_minutes": row.lateness_minutes,
                "completion_basis_points": row.completion_basis_points,
            }
            for row in rows
        ],
    )


DUE_CARRIER_HEADERS = (
    "carrier_id",
    "invoices",
    "total_cents",
    "soonest_days_until",
)


def export_due_carriers(carriers: list[DueCarrier]) -> str:
    """The due list rolled up per carrier as CSV, the nearest date first.

    The rows are the ones the calling sheet prints, so a site that sends the file and a site
    that sends the page are sending the same round of calls.
    """

    return write_csv(
        DUE_CARRIER_HEADERS,
        [
            {
                "carrier_id": carrier.carrier_id,
                "invoices": carrier.invoices,
                "total_cents": carrier.total_cents,
                "soonest_days_until": carrier.soonest_days_until,
            }
            for carrier in carriers
        ],
    )


INVOICE_CARRIER_HEADERS = (
    "carrier_id",
    "carrier_name",
    "invoice_count",
    "billed_cents",
    "outstanding_cents",
    "settled_cents",
)


def export_invoice_carriers(carriers: list[InvoiceCarrier]) -> str:
    """What each carrier was billed at a site as CSV, with what is still owed and what settled."""

    return write_csv(
        INVOICE_CARRIER_HEADERS,
        [
            {
                "carrier_id": carrier.carrier_id,
                "carrier_name": carrier.name,
                "invoice_count": carrier.invoice_count,
                "billed_cents": carrier.billed_cents,
                "outstanding_cents": carrier.outstanding_cents,
                "settled_cents": carrier.settled_cents,
            }
            for carrier in carriers
        ],
    )


DISPUTE_MONTH_HEADERS = (
    "month_start",
    "open_count",
    "contested_cents",
    "oldest_days",
)


def export_disputes_by_month(months: list[DisputeMonth]) -> str:
    """The open objections by the month they were raised in, as CSV."""

    return write_csv(
        DISPUTE_MONTH_HEADERS,
        [
            {
                "month_start": month.month_start.isoformat(),
                "open_count": month.open_count,
                "contested_cents": month.contested_cents,
                "oldest_days": month.oldest_days,
            }
            for month in months
        ],
    )


def export_tax_months(rows: list[TaxMonth]) -> str:
    """The tax month by month, as CSV, one row per month."""

    return write_csv(
        (
            "month_start",
            "invoices",
            "subtotal_cents",
            "tax_cents",
            "credited_tax_cents",
            "net_tax_cents",
        ),
        [
            {
                "month_start": row.month_start.isoformat(),
                "invoices": row.invoices,
                "subtotal_cents": row.subtotal_cents,
                "tax_cents": row.tax_cents,
                "credited_tax_cents": row.credited_tax_cents,
                "net_tax_cents": row.net_tax_cents,
            }
            for row in rows
        ],
    )


def export_tax_sites(rows: list[tuple[str, TaxSlice]]) -> str:
    """The group's tax, as CSV, one row per site, with the total at the foot."""

    lines = ["site,invoices,subtotal_cents,tax_cents,credited_tax_cents,net_tax_cents"]
    for code, found in rows:
        lines.append(
            ",".join(
                (
                    code,
                    str(found.invoices),
                    str(found.subtotal_cents),
                    str(found.tax_cents),
                    str(found.credited_tax_cents),
                    str(found.net_tax_cents),
                )
            )
        )
    total = sum(found.net_tax_cents for _code, found in rows)
    lines.append(f"total,,,{total}")
    return "\n".join(lines) + "\n"
