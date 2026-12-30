"""Metrics use case: one snapshot, built from grouped queries."""

from __future__ import annotations

from bayline.domain.metrics import SiteMetrics
from bayline.services.billing import outstanding_for
from bayline.store import repositories
from bayline.store.db import Database


def _count(database: Database, sql: str, parameters: tuple[object, ...] = ()) -> int:
    row = database.query_one(sql, parameters)
    return 0 if row is None else int(row[0])


def site_metrics(database: Database) -> SiteMetrics:
    """Read the counters a dashboard needs in a fixed number of queries."""

    return SiteMetrics(
        facilities=_count(database, "SELECT COUNT(*) FROM facilities"),
        doors_active=_count(database, "SELECT COUNT(*) FROM doors WHERE status = 'active'"),
        doors_out_of_service=_count(
            database, "SELECT COUNT(*) FROM doors WHERE status = 'out_of_service'"
        ),
        carriers_active=_count(database, "SELECT COUNT(*) FROM carriers WHERE status = 'active'"),
        carriers_inactive=_count(
            database, "SELECT COUNT(*) FROM carriers WHERE status = 'inactive'"
        ),
        contracts_active=_count(database, "SELECT COUNT(*) FROM contracts WHERE status = 'active'"),
        appointments_booked=_count(
            database,
            "SELECT COUNT(*) FROM appointments "
            "WHERE status IN ('requested', 'confirmed', 'checked_in', 'at_door')",
        ),
        appointments_completed=_count(
            database, "SELECT COUNT(*) FROM appointments WHERE status = 'completed'"
        ),
        trailers_on_site=_count(
            database,
            "SELECT COUNT(*) FROM gate_events AS arrival "
            "WHERE arrival.kind = 'arrival' AND NOT EXISTS ("
            "  SELECT 1 FROM gate_events AS departure "
            "  WHERE departure.facility_id = arrival.facility_id "
            "    AND departure.trailer_number = arrival.trailer_number "
            "    AND departure.kind = 'departure' "
            "    AND departure.occurred_at > arrival.occurred_at)",
        ),
        invoices_draft=_count(database, "SELECT COUNT(*) FROM invoices WHERE status = 'draft'"),
        invoices_issued=_count(database, "SELECT COUNT(*) FROM invoices WHERE status = 'issued'"),
        outstanding_cents=sum(
            outstanding_for(database, invoice)
            for invoice in repositories.invoices.list_issued(database)
        ),
        disputes_open=_count(database, "SELECT COUNT(*) FROM disputes WHERE status = 'open'"),
    )
