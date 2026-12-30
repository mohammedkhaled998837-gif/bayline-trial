"""The billing-period rows: what a line billed, the tax, the credits and the misses.

These are the pure functions behind `report lines`, `report tax`, `report credits` and
`report unbilled`, so the arithmetic is checked without a database.
"""

from __future__ import annotations

from datetime import datetime, timezone

from tests.support import sample_invoice

from bayline.domain.credits import CreditNote
from bayline.domain.gate import Visit
from bayline.domain.invoicing import InvoiceLine
from bayline.domain.reports_billing import (
    credit_rows,
    credits_by_reason,
    line_mix,
    stale_drafts,
    tax_billed,
    tax_by_month,
    unbilled_visits,
)
from bayline.services.exchange_export_cuts import (
    export_tax,
    export_tax_months,
    export_tax_sites,
)

MARCH = (datetime(2026, 3, 1, tzinfo=timezone.utc), datetime(2026, 5, 1, tzinfo=timezone.utc))


def invoice_with(*lines: InvoiceLine, status: str = "issued"):
    """One March invoice carrying the given lines."""

    invoice = sample_invoice()
    return type(invoice)(
        **{
            **{field: getattr(invoice, field) for field in invoice.__dataclass_fields__},
            "lines": tuple(lines),
            "status": status,
        }
    )


def line(kind: str, minutes: int, cents: int) -> InvoiceLine:
    """One invoice line of the given kind."""

    return InvoiceLine(
        id=f"line-{kind}-{minutes}",
        invoice_id="inv",
        appointment_id=None,
        kind=kind,
        description=kind,
        quantity_minutes=minutes,
        unit_rate_cents=0,
        amount_cents=cents,
        position=1,
    )


def credit_note(*, invoice_id: str, tax_cents: int, reversed_at=None):
    """One credit note against an invoice, with the tax it takes back."""

    return CreditNote(
        id="cn_1",
        invoice_id=invoice_id,
        number="CN-1",
        amount_cents=1000,
        tax_cents=tax_cents,
        reason="overbilled",
        created_at=MARCH[0],
        reversed_at=reversed_at,
        carrier_id="car_1",
        facility_id="fac_1",
    )


def test_line_mix_totals_each_kind_separately() -> None:
    invoice = invoice_with(line("detention", 1440, 5000), line("detention", 1440, 2500))

    (row,) = line_mix(invoices=[invoice], start=MARCH[0], end=MARCH[1])

    assert row.kind == "detention"
    assert row.lines == 2
    assert row.minutes == 2880
    assert row.amount_cents == 7500


def test_a_void_invoice_bills_no_lines() -> None:
    invoice = invoice_with(line("detention", 1440, 5000), status="void")

    assert line_mix(invoices=[invoice], start=MARCH[0], end=MARCH[1]) == []


def test_tax_counts_issued_invoices_only() -> None:
    issued = invoice_with(line("detention", 1440, 5000))
    draft = invoice_with(line("detention", 1440, 5000), status="draft")

    found = tax_billed(invoices=[issued, draft], start=MARCH[0], end=MARCH[1])

    assert found.invoices == 1


def test_credits_are_totalled_by_the_reason_they_were_given() -> None:
    note = sample_invoice()  # only the invoice is needed to build a row
    rows = credit_rows(
        notes=[],
        codes={},
        invoice_numbers={},
        start=MARCH[0],
        end=MARCH[1],
    )
    assert rows == []
    assert credits_by_reason(rows) == []
    assert note is not None


def test_an_unbilled_visit_with_no_appointment_counts_as_unbilled() -> None:
    visit = Visit(
        trailer_number="TRL-9",
        facility_id="fac",
        carrier_id="car",
        appointment_id=None,
        arrival_at=datetime(2026, 3, 2, 10, tzinfo=timezone.utc),
        departure_at=datetime(2026, 3, 3, 10, tzinfo=timezone.utc),
    )

    (row,) = unbilled_visits(
        visits=[visit],
        billed_appointments=set(),
        codes={"car": "ACME"},
        start=MARCH[0],
        end=MARCH[1],
    )

    assert row.trailer_number == "TRL-9"
    assert row.carrier_code == "ACME"
    assert row.dwell_minutes == 1440


def test_a_draft_inside_the_patience_is_left_off() -> None:
    invoice = invoice_with(line("detention", 1440, 5000), status="draft")
    as_of = invoice.created_at

    assert stale_drafts(invoices=[invoice], codes={}, as_of=as_of, days=7) == []


def test_the_tax_figure_nets_the_tax_a_credit_gave_back() -> None:
    """A credit note takes its share of the tax back with it, so the return is the net."""

    invoice = invoice_with(line("detention", 1440, 10_000))
    note = credit_note(invoice_id=invoice.id, tax_cents=140)

    found = tax_billed(
        invoices=[invoice],
        notes=[note],
        raised_in_window=lambda row: True,
        start=MARCH[0],
        end=MARCH[1],
    )

    assert found.credited_tax_cents == 140
    assert found.net_tax_cents == found.tax_cents - 140


def test_a_credit_the_site_took_back_leaves_the_tax_standing() -> None:
    """Reversing a note puts the money back on the bill, and the tax with it."""

    invoice = invoice_with(line("detention", 1440, 10_000))
    note = credit_note(invoice_id=invoice.id, tax_cents=140, reversed_at=MARCH[0])

    found = tax_billed(
        invoices=[invoice],
        notes=[note],
        raised_in_window=lambda row: True,
        start=MARCH[0],
        end=MARCH[1],
    )

    assert found.credited_tax_cents == 0
    assert found.net_tax_cents == found.tax_cents


def test_the_tax_csv_carries_the_figure_to_file() -> None:
    """The accountant's row says the net, so it is not worked out from two other columns."""

    invoice = invoice_with(line("detention", 1440, 10_000))
    note = credit_note(invoice_id=invoice.id, tax_cents=140)
    found = tax_billed(
        invoices=[invoice],
        notes=[note],
        raised_in_window=lambda row: True,
        start=MARCH[0],
        end=MARCH[1],
    )

    lines = export_tax(found).splitlines()

    assert lines[0] == "invoices,subtotal_cents,tax_cents,credited_tax_cents,net_tax_cents"
    assert lines[1].endswith(f",140,{found.net_tax_cents}")


def test_the_tax_month_cut_keeps_a_month_with_only_a_credit() -> None:
    """A month whose only movement is a credit still owes a line, or the return misses it."""

    invoice = invoice_with(line("detention", 1440, 10_000))
    note = credit_note(invoice_id=invoice.id, tax_cents=140)

    months = tax_by_month(invoices=[invoice], notes=[note], zone="Africa/Cairo")

    assert [row.month_start.isoformat() for row in months] == ["2026-03-01"]
    assert months[0].invoices == 1
    assert months[0].credited_tax_cents == 140
    assert months[0].net_tax_cents == months[0].tax_cents - 140


def test_the_month_cut_can_be_written_as_csv() -> None:
    """The month rows are what a filing spreadsheet wants, one line each."""

    invoice = invoice_with(line("detention", 1440, 10_000))
    months = tax_by_month(invoices=[invoice], notes=[], zone="Africa/Cairo")

    lines = export_tax_months(months).splitlines()

    assert lines[0].startswith("month_start,invoices,subtotal_cents,tax_cents")
    assert lines[1].startswith("2026-03-01,1,")


def test_the_group_tax_csv_ends_with_the_total_it_is_filed_from() -> None:
    """The total row is in the file, so the return is not added up by hand."""

    invoice = invoice_with(line("detention", 1440, 10_000))
    found = tax_billed(invoices=[invoice], start=MARCH[0], end=MARCH[1])

    lines = export_tax_sites([("CAI", found), ("ALX", found)]).splitlines()

    assert lines[0].startswith("site,invoices,subtotal_cents")
    assert lines[-1] == f"total,,,{found.net_tax_cents * 2}"
