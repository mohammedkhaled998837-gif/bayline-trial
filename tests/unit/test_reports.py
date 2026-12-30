"""Report arithmetic and the queries that feed it."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from tests.support import sample_invoice, sample_refund

from bayline.cli.commands.reports_shared import percent_text
from bayline.domain.appointments import Appointment
from bayline.domain.carrier_scorecards import carrier_scorecards
from bayline.domain.detention_reports import (
    detention_summary,
    detention_weeks,
)
from bayline.domain.finance import charge_for_days, late_charges
from bayline.domain.gate import Visit
from bayline.domain.invoicing import Invoice, InvoiceLine
from bayline.domain.reports import (
    DoorUtilization,
    carrier_dwell,
    door_utilization,
)
from bayline.domain.reports_money import (
    STALE_AFTER_DAYS,
    CashRow,
    DriftRow,
    HeldRow,
)
from bayline.domain.reports_money_aging import (
    aging_by_carrier,
    invoice_aging,
)
from bayline.domain.reports_money_cash import (
    month_slices,
)
from bayline.domain.reports_money_due import (
    DueRow,
    due_by_carrier,
    due_calendar,
)
from bayline.domain.reports_money_refunds import (
    refund_summary,
    refund_weeks,
)
from bayline.errors import ValidationError
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _appointment(**changes: object) -> Appointment:
    base: dict[str, object] = {
        "id": "apt_1",
        "facility_id": "fac_a",
        "door_id": "dor_1",
        "carrier_id": "car_1",
        "shipment_id": None,
        "kind": "live",
        "window_start": MOMENT,
        "window_end": MOMENT + timedelta(hours=2),
        "status": "confirmed",
        "created_at": MOMENT,
        "updated_at": MOMENT,
    }
    base.update(changes)
    return Appointment(**base)  # type: ignore[arg-type]


def _visit(**changes: object) -> Visit:
    base: dict[str, object] = {
        "trailer_number": "TRL-1",
        "facility_id": "fac_a",
        "carrier_id": "car_1",
        "appointment_id": None,
        "arrival_at": MOMENT,
        "departure_at": MOMENT + timedelta(hours=3),
    }
    base.update(changes)
    return Visit(**base)  # type: ignore[arg-type]


def _invoice(**changes: object) -> Invoice:
    base: dict[str, object] = {
        "id": "inv_1",
        "facility_id": "fac_a",
        "carrier_id": "car_1",
        "number": "NORTH-2026-00001",
        "period_start": MOMENT,
        "period_end": MOMENT + timedelta(days=30),
        "status": "issued",
        "issued_at": MOMENT,
        "due_at": MOMENT + timedelta(days=30),
        "subtotal_cents": 5000,
        "tax_cents": 0,
        "total_cents": 5000,
        "created_at": MOMENT,
        "updated_at": MOMENT,
        "lines": (
            InvoiceLine(
                id="inl_1",
                invoice_id="inv_1",
                appointment_id=None,
                kind="detention",
                description="Detention",
                quantity_minutes=1440,
                unit_rate_cents=5000,
                amount_cents=5000,
                position=1,
            ),
        ),
    }
    base.update(changes)
    return Invoice(**base)  # type: ignore[arg-type]


def test_door_utilization_counts_live_bookings_only() -> None:
    appointments = [
        _appointment(),
        _appointment(id="apt_2", status="cancelled"),
        _appointment(id="apt_3", door_id=None),
        _appointment(id="apt_4", door_id="dor_2"),
    ]

    rows = door_utilization(
        appointments=appointments,
        door_codes={"dor_1": "DOCK-1", "dor_2": "DOCK-2"},
        window_minutes=480,
    )

    assert [(row.door_code, row.appointments) for row in rows] == [
        ("DOCK-1", 1),
        ("DOCK-2", 1),
    ]
    assert rows[0].booked_minutes == 120
    assert rows[0].utilization_basis_points == 2500


def test_door_utilization_refuses_an_empty_window() -> None:
    with pytest.raises(ValidationError):
        door_utilization(appointments=[], door_codes={}, window_minutes=0)


def test_carrier_dwell_reports_average_and_longest() -> None:
    visits = [
        _visit(),
        _visit(trailer_number="TRL-2", departure_at=MOMENT + timedelta(hours=5)),
        _visit(trailer_number="TRL-3", departure_at=None),
    ]

    rows = carrier_dwell(visits=visits, as_of=MOMENT + timedelta(hours=6))

    assert rows[0].visits == 3
    assert rows[0].longest_dwell_minutes == 360
    assert rows[0].open_visits == 1
    assert rows[0].average_dwell_minutes == (180 + 300 + 360) // 3


def test_invoice_aging_buckets_issued_invoices() -> None:
    invoices = [
        _invoice(issued_at=MOMENT),
        _invoice(id="inv_2", issued_at=MOMENT - timedelta(days=45)),
        _invoice(id="inv_3", issued_at=MOMENT - timedelta(days=200)),
        _invoice(id="inv_4", status="draft", issued_at=None),
        _invoice(id="inv_5", status="paid", issued_at=MOMENT - timedelta(days=10)),
    ]

    buckets = invoice_aging(invoices=invoices, as_of=MOMENT)

    assert [(bucket.label, bucket.invoice_count) for bucket in buckets] == [
        ("0-30 days", 1),
        ("31-60 days", 1),
        ("61-90 days", 0),
        ("90+ days", 1),
    ]
    assert buckets[1].total_cents == 5000


def test_aging_reports_what_is_still_owed_rather_than_the_total() -> None:
    invoice = _invoice(total_cents=5000)

    buckets = invoice_aging(invoices=[invoice], as_of=MOMENT, outstanding={invoice.id: 1200})

    assert [bucket.total_cents for bucket in buckets if bucket.invoice_count] == [1200]


@pytest.mark.parametrize(
    ("status", "issued_at"),
    [("void", MOMENT), ("draft", None)],
    ids=["void", "draft"],
)
def test_detention_summary_counts_only_billed_invoices(status: str, issued_at: object) -> None:
    invoices = [_invoice(), _invoice(id="inv_2", status=status, issued_at=issued_at)]

    rows = detention_summary(invoices=invoices)

    assert len(rows) == 1
    assert rows[0].invoices == 1
    assert rows[0].billable_minutes == 1440
    assert rows[0].total_cents == 5000


def _seeded_facility(database: Database) -> str:
    """A facility with one door, one booked appointment and one completed stay."""

    from bayline.services.appointments import advance_appointment, create_appointment
    from bayline.services.carriers import create_carrier
    from bayline.services.doors import create_door
    from bayline.services.facilities import create_facility
    from bayline.services.gate import record_gate_event

    facility = create_facility(
        database,
        code="NORTH",
        name="North",
        timezone_name="Africa/Cairo",
        actor="amira",
        moment=MOMENT,
    )
    carrier = create_carrier(database, code="ACME", name="Acme", actor="amira", moment=MOMENT)
    door = create_door(
        database,
        facility_id=facility.id,
        code="DOCK-1",
        kind="dock",
        trailer_limit_ft=53,
        actor="amira",
        moment=MOMENT,
    )
    appointment = create_appointment(
        database,
        facility_id=facility.id,
        carrier_id=carrier.id,
        kind="live",
        door_id=door.id,
        window_start=MOMENT + timedelta(hours=1),
        window_end=MOMENT + timedelta(hours=3),
        actor="amira",
        moment=MOMENT,
    )
    advance_appointment(database, appointment.id, status="confirmed", actor="amira", moment=MOMENT)
    for kind, offset in (("arrival", 1), ("departure", 6)):
        if kind == "departure":
            advance_appointment(
                database, appointment.id, status="checked_in", actor="amira", moment=MOMENT
            )
        record_gate_event(
            database,
            facility_id=facility.id,
            carrier_id=carrier.id,
            trailer_number="TRL-1",
            kind=kind,
            occurred_at=MOMENT + timedelta(hours=offset),
            appointment_id=appointment.id,
            actor="gate",
            moment=MOMENT,
        )
    return facility.id


def test_service_reports_over_a_seeded_database() -> None:
    from bayline.services.reports_carriers import aging_report
    from bayline.services.reports_detention import detention_report
    from bayline.services.reports_doors import door_utilization_report, dwell_report
    from bayline.store.db import Database
    from bayline.store.migrations import apply_pending

    with Database.in_memory() as database:
        apply_pending(database)
        facility_id = _seeded_facility(database)

        utilization = door_utilization_report(
            database,
            facility_id,
            start=MOMENT,
            end=MOMENT + timedelta(hours=10),
        )
        dwell = dwell_report(database, facility_id, start=MOMENT, end=MOMENT + timedelta(hours=10))
        aging = aging_report(database, facility_id, as_of=MOMENT)
        detention = detention_report(
            database, facility_id, start=MOMENT, end=MOMENT + timedelta(days=1)
        )

    assert utilization[0].appointments == 1
    assert utilization[0].booked_minutes == 120
    assert dwell[0].visits == 1
    assert dwell[0].longest_dwell_minutes == 300
    assert aging[0].invoice_count == 0
    assert detention == []


def test_a_scorecard_counts_every_booking_outcome() -> None:
    appointments = [
        _appointment(id="apt_1", status="completed"),
        _appointment(id="apt_2", status="no_show"),
        _appointment(id="apt_3", status="cancelled"),
        _appointment(id="apt_4", status="confirmed"),
    ]
    cards = carrier_scorecards(appointments=appointments, visits=[])

    assert len(cards) == 1
    card = cards[0]
    assert (card.booked, card.completed, card.no_shows, card.cancelled, card.open_bookings) == (
        4,
        1,
        1,
        1,
        1,
    )
    assert card.settled == 3
    assert card.completion_basis_points == 3333


def test_a_scorecard_measures_lateness_against_the_booked_window() -> None:
    appointment = _appointment(id="apt_1", status="completed")
    visits = [
        _visit(appointment_id="apt_1", arrival_at=MOMENT + timedelta(minutes=45)),
        _visit(appointment_id="apt_1", arrival_at=MOMENT + timedelta(minutes=15)),
    ]
    cards = carrier_scorecards(appointments=[appointment], visits=visits, grace_minutes=20)

    card = cards[0]
    assert card.arrivals == 2
    assert card.late_arrivals == 1
    assert card.average_lateness_minutes == pytest.approx(45.0)


def test_an_arrival_without_a_booking_counts_but_is_never_late() -> None:
    visits = [_visit(appointment_id=None, arrival_at=MOMENT + timedelta(hours=5))]
    cards = carrier_scorecards(appointments=[], visits=visits)

    assert cards[0].booked == 0
    assert cards[0].arrivals == 1
    assert cards[0].late_arrivals == 0
    assert cards[0].completion_basis_points == 0


def test_a_carrier_with_only_visits_still_gets_a_row() -> None:
    cards = carrier_scorecards(appointments=[], visits=[_visit(carrier_id="car_9")])

    assert [card.carrier_id for card in cards] == ["car_9"]


def test_door_utilization_rounds_a_half_basis_point_up() -> None:
    """1 of 32 minutes is 312.5 basis points; the report says 313, not 312."""

    row = DoorUtilization(
        door_id="d1", door_code="D-1", appointments=1, booked_minutes=1, available_minutes=32
    )
    assert row.utilization_basis_points == 313


def test_door_utilization_of_a_door_that_never_opened_is_zero() -> None:
    row = DoorUtilization(
        door_id="d1", door_code="D-1", appointments=0, booked_minutes=0, available_minutes=0
    )
    assert row.utilization_basis_points == 0


def test_a_percentage_in_a_table_is_the_same_number_as_the_json() -> None:
    """The door table and the door JSON both come from the basis points."""

    assert percent_text(2500) == "25.0%"
    assert percent_text(313) == "3.1%"
    assert percent_text(0) == "0.0%"
    assert percent_text(9999) == "100.0%"
    # 3125 basis points is 31.25 percent: half-up says 31.3, truncation says 31.2.
    assert percent_text(3125) == "31.3%"


def test_refunds_are_summed_per_carrier_worst_first() -> None:
    """The report answers "what did we send back", so the biggest goes first."""

    summaries = refund_summary(
        refunds=[
            sample_refund(amount_cents=1000),
            sample_refund(amount_cents=2500),
        ]
    )

    assert [row.carrier_id for row in summaries] == ["car_1"]
    assert summaries[0].refunds == 2
    assert summaries[0].total_cents == 3500


def test_a_period_with_no_refunds_reports_nothing() -> None:
    assert refund_summary(refunds=[]) == []


def test_a_late_charge_is_the_rate_for_the_days_it_is_late() -> None:
    """One rule: the money owed, times the annual rate, times the days over a year."""

    full_year = charge_for_days(outstanding_cents=100_000, days_late=365, annual_basis_points=1200)
    assert full_year == 12_000
    assert charge_for_days(outstanding_cents=100_000, days_late=0, annual_basis_points=1200) == 0
    assert charge_for_days(outstanding_cents=0, days_late=30, annual_basis_points=1200) == 0
    # A rate of zero is a site that does not charge for late payment.
    assert charge_for_days(outstanding_cents=100_000, days_late=90, annual_basis_points=0) == 0


def test_the_late_list_groups_by_carrier_and_skips_the_grace() -> None:
    """Only invoices past their due date and the grace period appear."""

    due = datetime(2026, 3, 1, tzinfo=timezone.utc)
    as_of = datetime(2026, 4, 1, tzinfo=timezone.utc)
    late = sample_invoice(id="inv_late", carrier_id="car_1", due_at=due)
    fresh = sample_invoice(
        id="inv_fresh", carrier_id="car_1", due_at=datetime(2026, 4, 5, tzinfo=timezone.utc)
    )

    rows = late_charges(
        invoices=[late, fresh],
        outstanding={"inv_late": 10_000, "inv_fresh": 5_000},
        as_of=as_of,
        grace_days=0,
        annual_basis_points=1200,
    )

    assert len(rows) == 1
    assert [invoice.invoice_id for invoice in rows[0].invoices] == ["inv_late"]
    assert rows[0].days_late == 31
    assert rows[0].outstanding_cents == 10_000
    assert rows[0].charge_cents > 0


def test_a_drift_row_knows_whether_it_agrees() -> None:
    """One property answers the only question the report asks."""

    agrees = DriftRow(carrier_id="car_1", statement_cents=5000, invoices_cents=5000)
    differs = DriftRow(carrier_id="car_2", statement_cents=5000, invoices_cents=3000)

    assert agrees.agrees
    assert agrees.difference_cents == 0
    assert not differs.agrees
    assert differs.difference_cents == 2000


def test_a_holding_older_than_a_month_is_stale() -> None:
    """The age is what turns a list of holdings into a queue."""

    young = HeldRow(
        receipt_id="pay_1",
        carrier_id="car_1",
        facility_id="fac_1",
        reference="CHQ-1",
        received_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
        held_cents=1000,
        age_days=30,
    )
    old = HeldRow(
        receipt_id="pay_2",
        carrier_id="car_1",
        facility_id="fac_1",
        reference="CHQ-2",
        received_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        held_cents=500,
        age_days=31,
    )

    assert not young.stale
    assert old.stale
    assert STALE_AFTER_DAYS == 30


def test_due_calendar_keeps_the_window_and_drops_the_past() -> None:
    invoices = [
        _invoice(due_at=MOMENT + timedelta(days=3)),
        _invoice(id="inv_2", number="NORTH-2026-00002", due_at=MOMENT),
        _invoice(id="inv_3", number="NORTH-2026-00003", due_at=MOMENT - timedelta(days=1)),
        _invoice(id="inv_4", number="NORTH-2026-00004", due_at=MOMENT + timedelta(days=40)),
    ]

    rows = due_calendar(invoices=invoices, as_of=MOMENT, within_days=14)

    assert [(row.number, row.days_until) for row in rows] == [
        ("NORTH-2026-00002", 0),
        ("NORTH-2026-00001", 3),
    ]


def test_due_calendar_reports_what_is_still_owed_not_the_total() -> None:
    invoices = [
        _invoice(due_at=MOMENT + timedelta(days=5)),
        _invoice(id="inv_2", number="NORTH-2026-00002", due_at=MOMENT + timedelta(days=6)),
    ]

    rows = due_calendar(
        invoices=invoices,
        as_of=MOMENT,
        within_days=7,
        outstanding={"inv_1": 1200, "inv_2": 0},
    )

    assert [(row.number, row.outstanding_cents) for row in rows] == [("NORTH-2026-00001", 1200)]


def test_due_calendar_skips_invoices_that_are_not_issued() -> None:
    invoices = [
        _invoice(due_at=MOMENT + timedelta(days=2)),
        _invoice(id="inv_2", number="NORTH-2026-00002", status="draft"),
        _invoice(id="inv_3", number="NORTH-2026-00003", status="void"),
        _invoice(id="inv_4", number="NORTH-2026-00004", due_at=None),
    ]

    rows = due_calendar(invoices=invoices, as_of=MOMENT, within_days=30)

    assert [row.number for row in rows] == ["NORTH-2026-00001"]


def test_due_calendar_sorts_by_date_then_number() -> None:
    invoices = [
        _invoice(id="inv_3", number="NORTH-2026-00003", due_at=MOMENT + timedelta(days=4)),
        _invoice(id="inv_2", number="NORTH-2026-00002", due_at=MOMENT + timedelta(days=1)),
        _invoice(id="inv_1", number="NORTH-2026-00001", due_at=MOMENT + timedelta(days=1)),
    ]

    rows = due_calendar(invoices=invoices, as_of=MOMENT, within_days=7)

    assert [row.number for row in rows] == [
        "NORTH-2026-00001",
        "NORTH-2026-00002",
        "NORTH-2026-00003",
    ]


def test_due_calendar_within_zero_is_today_only() -> None:
    invoices = [
        _invoice(due_at=MOMENT),
        _invoice(id="inv_2", number="NORTH-2026-00002", due_at=MOMENT + timedelta(minutes=1)),
    ]

    rows = due_calendar(invoices=invoices, as_of=MOMENT, within_days=0)

    assert [row.number for row in rows] == ["NORTH-2026-00001"]


def test_the_due_list_rolls_up_per_carrier() -> None:
    rows = [
        DueRow(
            invoice_id="inv_1",
            number="NORTH-2026-00001",
            carrier_id="car_b",
            due_at=MOMENT + timedelta(days=2),
            days_until=2,
            outstanding_cents=1000,
        ),
        DueRow(
            invoice_id="inv_2",
            number="NORTH-2026-00002",
            carrier_id="car_b",
            due_at=MOMENT + timedelta(days=5),
            days_until=5,
            outstanding_cents=500,
        ),
        DueRow(
            invoice_id="inv_3",
            number="NORTH-2026-00003",
            carrier_id="car_a",
            due_at=MOMENT + timedelta(days=4),
            days_until=4,
            outstanding_cents=700,
        ),
    ]

    rolled = due_by_carrier(rows=rows)

    assert [
        (row.carrier_id, row.invoices, row.total_cents, row.soonest_days_until) for row in rolled
    ] == [
        ("car_b", 2, 1500, 2),
        ("car_a", 1, 700, 4),
    ]


def test_rolling_up_an_empty_due_list_answers_nothing() -> None:
    assert due_by_carrier(rows=[]) == []


def test_detention_is_grouped_by_the_week_the_trailer_left() -> None:
    first = _invoice(
        id="inv_1",
        lines=(
            InvoiceLine(
                id="inl_1",
                invoice_id="inv_1",
                appointment_id="apt_1",
                kind="detention",
                description="Detention beyond free time",
                quantity_minutes=1440,
                unit_rate_cents=5000,
                amount_cents=5000,
                position=1,
            ),
        ),
    )
    second = _invoice(
        id="inv_2",
        number="NORTH-2026-00002",
        period_start=MOMENT + timedelta(days=10),
        lines=(
            InvoiceLine(
                id="inl_2",
                invoice_id="inv_2",
                appointment_id="apt_2",
                kind="detention",
                description="Detention beyond free time",
                quantity_minutes=2880,
                unit_rate_cents=5000,
                amount_cents=10000,
                position=1,
            ),
        ),
    )
    departures = {
        "apt_1": datetime(2026, 3, 4, 12, 0, tzinfo=timezone.utc),
        "apt_2": datetime(2026, 3, 11, 9, 0, tzinfo=timezone.utc),
    }

    weeks = detention_weeks(invoices=[first, second], departures=departures, zone="UTC")

    assert [
        (week.week_start.isoformat(), week.lines, week.billable_minutes, week.total_cents)
        for week in weeks
    ] == [
        ("2026-03-02", 1, 1440, 5000),
        ("2026-03-09", 1, 2880, 10000),
    ]


def test_a_line_with_no_visit_falls_back_to_the_invoice_period() -> None:
    invoice = _invoice()

    weeks = detention_weeks(invoices=[invoice], departures={}, zone="UTC")

    assert [week.week_start.isoformat() for week in weeks] == ["2026-03-02"]


def test_detention_weeks_skip_invoices_that_do_not_stand() -> None:
    invoice = _invoice(status="void")

    assert detention_weeks(invoices=[invoice], departures={}, zone="UTC") == []


def test_aging_per_carrier_reuses_the_site_bands() -> None:
    invoices = [
        _invoice(issued_at=MOMENT, carrier_id="car_a"),
        _invoice(
            id="inv_2",
            number="NORTH-2026-00002",
            issued_at=MOMENT - timedelta(days=45),
            carrier_id="car_a",
        ),
        _invoice(
            id="inv_3",
            number="NORTH-2026-00003",
            issued_at=MOMENT - timedelta(days=5),
            carrier_id="car_b",
        ),
    ]

    rolled = aging_by_carrier(invoices=invoices, as_of=MOMENT)

    assert [(row.carrier_id, row.total_cents, row.oldest_label) for row in rolled] == [
        ("car_a", 10000, "31-60 days"),
        ("car_b", 5000, "0-30 days"),
    ]
    site = invoice_aging(invoices=invoices, as_of=MOMENT)
    for carrier in rolled:
        for index, bucket in enumerate(carrier.buckets):
            assert bucket.label == site[index].label


def test_aging_per_carrier_keeps_each_band_total() -> None:
    invoices = [
        _invoice(issued_at=MOMENT),
        _invoice(id="inv_2", number="NORTH-2026-00002", issued_at=MOMENT - timedelta(days=200)),
    ]

    rolled = aging_by_carrier(invoices=invoices, as_of=MOMENT)

    assert [bucket.total_cents for bucket in rolled[0].buckets] == [5000, 0, 0, 5000]


def test_a_carrier_with_nothing_outstanding_reports_the_first_band() -> None:
    rolled = aging_by_carrier(invoices=[_invoice(status="draft", issued_at=None)], as_of=MOMENT)

    assert rolled[0].total_cents == 0
    assert rolled[0].oldest_label == "0-30 days"


def test_refunds_are_grouped_by_the_week_they_went_out() -> None:
    refunds = [
        sample_refund(refunded_at=MOMENT, amount_cents=500),
        replace(
            sample_refund(refunded_at=MOMENT + timedelta(days=3), amount_cents=700), id="ref_2"
        ),
        replace(
            sample_refund(refunded_at=MOMENT + timedelta(days=9), amount_cents=200),
            id="ref_3",
            invoice_id=None,
        ),
    ]

    weeks = refund_weeks(refunds=refunds, zone="UTC")

    assert [
        (week.week_start.isoformat(), week.refunds, week.total_cents, week.on_account_cents)
        for week in weeks
    ] == [
        ("2026-03-02", 2, 1200, 0),
        ("2026-03-09", 1, 200, 200),
    ]


def test_a_week_with_no_refunds_is_not_a_row() -> None:
    assert refund_weeks(refunds=[], zone="UTC") == []


def test_cash_can_be_cut_into_months() -> None:
    rows = [
        CashRow(
            payment_id="pay_1",
            kind="receipt",
            carrier_id="car_1",
            reference="CHQ-1",
            received_at=datetime(2026, 3, 4, 9, tzinfo=timezone.utc),
            amount_cents=5000,
            applied_cents=5000,
            unapplied_cents=0,
        ),
        CashRow(
            payment_id="ref_1",
            kind="refund",
            carrier_id="car_1",
            reference="overpaid",
            received_at=datetime(2026, 3, 20, 9, tzinfo=timezone.utc),
            amount_cents=1000,
            applied_cents=0,
            unapplied_cents=0,
        ),
        CashRow(
            payment_id="pay_2",
            kind="receipt",
            carrier_id="car_1",
            reference="CHQ-2",
            received_at=datetime(2026, 4, 2, 9, tzinfo=timezone.utc),
            amount_cents=3000,
            applied_cents=0,
            unapplied_cents=3000,
        ),
    ]

    months = month_slices(rows=rows, zone="UTC")

    assert [
        (month.month_start.isoformat(), month.receipts_cents, month.refunds_cents, month.net_cents)
        for month in months
    ] == [("2026-03-01", 5000, 1000, 4000), ("2026-04-01", 3000, 0, 3000)]
    assert months[1].held_cents == 3000


def test_a_month_is_cut_in_the_site_clock() -> None:
    rows = [
        CashRow(
            payment_id="pay_1",
            kind="receipt",
            carrier_id="car_1",
            reference="CHQ-1",
            received_at=datetime(2026, 3, 31, 22, 30, tzinfo=timezone.utc),
            amount_cents=5000,
            applied_cents=0,
            unapplied_cents=5000,
        )
    ]

    months = month_slices(rows=rows, zone="Africa/Cairo")

    assert [month.month_start.isoformat() for month in months] == ["2026-04-01"]
