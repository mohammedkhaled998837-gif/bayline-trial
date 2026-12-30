"""The JSON shape of each report.

Every report prints a table to a person and, with ``--json``, the same rows to a
program. The mapping from a domain row to JSON lives here so a field added to a
report is added in one place, next to the other reports rather than inside the
handlers that print them.
"""

from __future__ import annotations

from bayline.cli.commands.reports_shared import portfolio_payload
from bayline.domain.carrier_scorecards import CarrierScorecard
from bayline.domain.digest import Digest
from bayline.domain.peak import HourLoad
from bayline.domain.reports import (
    CarrierDuplicate,
    CarrierDwell,
    DoorIdle,
    DoorUtilization,
    OffHoursBooking,
)
from bayline.domain.reports_billing import (
    CreditReason,
    CreditRow,
    LineKindTotal,
    StaleDraft,
    UnbilledVisit,
)
from bayline.domain.reports_exposure import (
    ExposureRow,
)


def digest_payload(found: Digest) -> dict[str, object]:
    """The weekly digest as JSON."""

    return {
        "outstanding_cents": found.outstanding_cents,
        "overdue_cents": found.overdue_cents,
        "trailers_on_site": found.trailers_on_site,
        "held_cents": found.held_cents,
        "promised_cents": found.promised_cents,
        "calls_today": found.calls_today,
        "disputes_open": found.disputes_open,
        "oldest_dispute_days": found.oldest_dispute_days,
        "sites": [portfolio_payload(site) for site in found.sites],
        "late_carriers": [
            {
                "code": carrier.code,
                "invoices": carrier.invoices,
                "overdue_cents": carrier.overdue_cents,
                "oldest_days_late": carrier.oldest_days_late,
            }
            for carrier in found.late_carriers
        ],
        "over_limit": [
            {
                "code": account.code,
                "limit_cents": account.limit_cents,
                "owed_cents": account.owed_cents,
                "past_by_cents": account.past_by_cents,
            }
            for account in found.over_limit
        ],
        "over_limit_cents": found.over_limit_cents,
        "movement": {
            "invoices_issued": found.movement.invoices_issued,
            "billed_cents": found.movement.billed_cents,
            "credited_cents": found.movement.credited_cents,
            "collected_cents": found.movement.collected_cents,
            "refunded_cents": found.movement.refunded_cents,
            "net_cents": found.movement.net_cents,
        },
    }


def exposure_payload(row: ExposureRow) -> dict[str, object]:
    """One trailer still on site as JSON."""

    return {
        "trailer_number": row.trailer_number,
        "carrier_id": row.carrier_id,
        "appointment_id": row.appointment_id,
        "arrival_at": row.arrival_at.isoformat(),
        "dwell_minutes": row.dwell_minutes,
        "billable_minutes": row.billable_minutes,
        "accrued_cents": row.accrued_cents,
    }


def unbilled_payload(row: UnbilledVisit) -> dict[str, object]:
    """One finished stay nobody billed, as JSON."""

    return {
        "trailer_number": row.trailer_number,
        "carrier_code": row.carrier_code,
        "departure_at": row.departure_at.isoformat(),
        "dwell_minutes": row.dwell_minutes,
    }


def line_kind_payload(row: LineKindTotal) -> dict[str, object]:
    """One kind of invoice line as JSON."""

    return {
        "kind": row.kind,
        "lines": row.lines,
        "minutes": row.minutes,
        "amount_cents": row.amount_cents,
    }


def credit_reason_payload(row: CreditReason) -> dict[str, object]:
    """One reason for giving money back, as JSON."""

    return {"reason": row.reason, "notes": row.notes, "amount_cents": row.amount_cents}


def credit_payload(row: CreditRow) -> dict[str, object]:
    """One credit note as JSON."""

    return {
        "number": row.number,
        "carrier_code": row.carrier_code,
        "invoice_number": row.invoice_number,
        "amount_cents": row.amount_cents,
        "tax_cents": row.tax_cents,
        "reason": row.reason,
        "raised_at": row.raised_at.isoformat(),
        "reversed_at": None if row.reversed_at is None else row.reversed_at.isoformat(),
    }


def stale_draft_payload(row: StaleDraft) -> dict[str, object]:
    """One unissued draft invoice as JSON."""

    return {
        "invoice_id": row.invoice_id,
        "number": row.number,
        "carrier_code": row.carrier_code,
        "period_start": row.period_start.isoformat(),
        "period_end": row.period_end.isoformat(),
        "total_cents": row.total_cents,
        "age_days": row.age_days,
    }


def off_hours_payload(row: OffHoursBooking) -> dict[str, object]:
    """One booking that no longer fits the site's calendar, as JSON."""

    return {
        "appointment_id": row.appointment_id,
        "carrier_code": row.carrier_code,
        "door_code": row.door_code,
        "window_start": row.window_start.isoformat(),
        "window_end": row.window_end.isoformat(),
        "reason": row.reason,
    }


def duplicate_payload(row: CarrierDuplicate) -> dict[str, object]:
    """One shared contact detail as JSON."""

    return {
        "field": row.field,
        "value": row.value,
        "carrier_codes": list(row.carrier_codes),
        "carrier_ids": list(row.carrier_ids),
    }


def idle_payload(row: DoorIdle) -> dict[str, object]:
    """One door's empty days as JSON."""

    return {
        "door_id": row.door_id,
        "door_code": row.door_code,
        "days": row.days,
        "idle_days": row.idle_days,
        "longest_idle_run": row.longest_idle_run,
        "booked_minutes": row.booked_minutes,
    }


def overstay_payload(row: ExposureRow) -> dict[str, object]:
    """One trailer past its free time as JSON."""

    return {
        "trailer_number": row.trailer_number,
        "carrier_id": row.carrier_id,
        "appointment_id": row.appointment_id,
        "arrival_at": row.arrival_at.isoformat(),
        "dwell_minutes": row.dwell_minutes,
        "free_minutes": row.free_minutes,
        "minutes_over_free": row.minutes_over_free,
        "accrued_cents": row.accrued_cents,
    }


def peak_payload(row: HourLoad) -> dict[str, object]:
    """One hour of the day as JSON."""

    return {
        "hour": row.hour,
        "open_minutes": row.open_minutes,
        "booked_minutes": row.booked_minutes,
        "use_percent": row.use_percent,
    }


def utilization_payload(row: DoorUtilization) -> dict[str, object]:
    """One door's utilisation row as JSON."""

    return {
        "door_id": row.door_id,
        "door_code": row.door_code,
        "appointments": row.appointments,
        "booked_minutes": row.booked_minutes,
        "available_minutes": row.available_minutes,
        "utilization_basis_points": row.utilization_basis_points,
    }


def dwell_payload(row: CarrierDwell) -> dict[str, object]:
    """One carrier's dwell row as JSON."""

    return {
        "carrier_id": row.carrier_id,
        "visits": row.visits,
        "average_dwell_minutes": row.average_dwell_minutes,
        "longest_dwell_minutes": row.longest_dwell_minutes,
        "open_visits": row.open_visits,
    }


def scorecard_payload(row: CarrierScorecard) -> dict[str, object]:
    """One carrier's scorecard as JSON."""

    return {
        "carrier_id": row.carrier_id,
        "booked": row.booked,
        "completed": row.completed,
        "cancelled": row.cancelled,
        "no_shows": row.no_shows,
        "open_bookings": row.open_bookings,
        "arrivals": row.arrivals,
        "late_arrivals": row.late_arrivals,
        "average_lateness_minutes": round(row.average_lateness_minutes, 2),
        "completion_basis_points": row.completion_basis_points,
    }
