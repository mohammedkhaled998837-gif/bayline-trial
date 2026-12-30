"""The site snapshot counts what it says it counts."""

from __future__ import annotations

import io
import json
from datetime import datetime, timedelta

from tests.support import book_live_visit, build_site, make_carrier, make_facility

from bayline.domain.metrics import SiteMetrics
from bayline.observability import bind_context, clear_context, configure_logging
from bayline.services.metrics import site_metrics
from bayline.store.db import Database


def test_an_empty_database_reports_zeros(database: Database) -> None:
    snapshot = site_metrics(database)

    assert snapshot.facilities == 0
    assert snapshot.trailers_on_site == 0
    assert snapshot.outstanding_cents == 0
    assert len(snapshot.rows()) == 13


def test_the_snapshot_counts_registry_and_yard(database: Database, moment: datetime) -> None:
    make_facility(database, moment, code="SOUTH", name="South Yard")
    make_carrier(database, moment, code="BETA", name="Beta")
    site = build_site(database, moment)
    book_live_visit(database, site, moment, hours=26)

    snapshot = site_metrics(database)

    assert snapshot.facilities == 2
    assert snapshot.carriers_active == 2
    assert snapshot.contracts_active == 1
    assert snapshot.appointments_booked == 1
    assert snapshot.trailers_on_site == 0


def test_a_trailer_still_on_site_is_counted(database: Database, moment: datetime) -> None:
    from bayline.services.gate import record_gate_event

    site = build_site(database, moment)
    record_gate_event(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        trailer_number="TRL-7",
        kind="arrival",
        occurred_at=moment + timedelta(hours=1),
        actor="gate",
        moment=moment,
    )

    assert site_metrics(database).trailers_on_site == 1


def test_the_payload_groups_the_numbers(database: Database) -> None:
    payload = site_metrics(database).to_payload()

    assert payload["doors"] == {"active": 0, "out_of_service": 0}
    assert payload["invoices"] == {"draft": 0, "issued": 0}
    assert payload["outstanding_cents"] == 0


def test_metrics_dataclass_payload_round_trips() -> None:
    snapshot = SiteMetrics(
        facilities=1,
        doors_active=2,
        doors_out_of_service=0,
        carriers_active=1,
        carriers_inactive=0,
        contracts_active=1,
        appointments_booked=3,
        appointments_completed=1,
        trailers_on_site=1,
        invoices_draft=1,
        invoices_issued=0,
        outstanding_cents=0,
        disputes_open=0,
    )

    assert snapshot.to_payload()["appointments"] == {"booked": 3, "completed": 1}
    assert dict(snapshot.rows())["trailers on site"] == "1"


def test_logging_emits_one_json_object_per_record() -> None:
    stream = io.StringIO()
    logger = configure_logging("INFO", stream=stream)
    clear_context()
    bind_context(actor="amira", command="invoice")

    logger.info("invoice drafted", invoice="NORTH-2026-00001")

    payload = json.loads(stream.getvalue().strip())
    assert payload["level"] == "info"
    assert payload["event"] == "invoice drafted"
    assert payload["invoice"] == "NORTH-2026-00001"
    assert payload["actor"] == "amira"
    clear_context()


def test_an_unknown_level_falls_back_to_warning() -> None:
    stream = io.StringIO()
    logger = configure_logging("LOUD", stream=stream)

    logger.info("quiet")
    logger.warning("loud")

    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert [entry["event"] for entry in lines] == ["loud"]


def test_resolve_level_reads_the_environment() -> None:
    from bayline.observability import resolve_level

    assert resolve_level(None, environ={"BAYLINE_LOG_LEVEL": "debug"}) == "DEBUG"
    assert resolve_level(None, environ={"BAYLINE_LOG_LEVEL": "shout"}) == "WARNING"
    assert resolve_level("error") == "ERROR"
