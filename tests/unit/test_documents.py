"""The invoice page: what it must show, and that it stays inside its width."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from tests.support import (
    sample_carrier,
    sample_facility,
    sample_invoice,
)

from bayline.domain.credits import CreditNote
from bayline.domain.documents import render_carrier_remittance, render_invoice
from bayline.domain.documents_layout import WIDTH
from bayline.domain.invoicing import Invoice, InvoiceLine
from bayline.domain.payments import Payment
from bayline.domain.remittance import Remittance, RemittanceLine

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _render(invoice: Invoice, *, credits=None, payments=None, carrier=None) -> str:
    return render_invoice(
        invoice,
        facility=sample_facility(),
        carrier=carrier or sample_carrier(),
        credit_notes=credits or [],
        payments=payments or [],
    )


def _receipt(amount_cents: int, *, reference: str | None = None) -> Payment:
    """One receipt for the sample invoice, recorded against it."""

    return Payment(
        id="pay_1",
        facility_id="fac_1",
        invoice_id="inv_1",
        carrier_id="car_1",
        amount_cents=amount_cents,
        reference=reference,
        received_at=MOMENT,
        created_at=MOMENT,
    )


def _long_line_invoice() -> Invoice:
    """An invoice whose one description runs past the page width."""

    return sample_invoice(
        lines=(
            InvoiceLine(
                id="lin_1",
                invoice_id="inv_1",
                appointment_id=None,
                kind="detention",
                description="Detention beyond the free time agreed in contract STD",
                quantity_minutes=1440,
                unit_rate_cents=5000,
                amount_cents=5000,
                position=1,
            ),
        )
    )


def test_the_page_names_the_invoice_and_both_parties() -> None:
    page = _render(sample_invoice())

    assert "NORTH-2026-00001" in page
    assert "North Yard" in page
    assert "Acme Haulage" in page
    assert "billing@acme.example" in page


def test_the_page_shows_the_line_and_the_total() -> None:
    page = _render(sample_invoice())

    assert "Detention beyond free time" in page
    assert "$50.00" in page
    assert "Total" in page


def test_no_line_carries_trailing_whitespace() -> None:
    page = _render(sample_invoice())

    assert all(line == line.rstrip() for line in page.splitlines())


def test_a_long_description_wraps_instead_of_being_cut() -> None:
    page = _render(_long_line_invoice())

    assert "contract STD" in page
    assert "(24h00)" in page


def test_every_line_fits_the_page_width() -> None:
    page = _render(_long_line_invoice())

    assert all(len(line) <= WIDTH for line in page.splitlines())


def test_credits_and_receipts_lower_the_balance() -> None:
    credits = [
        CreditNote(
            id="crd_1",
            facility_id="fac_1",
            invoice_id="inv_1",
            carrier_id="car_1",
            number="CN-NORTH-2026-00001",
            amount_cents=1000,
            reason="door closed late",
            created_at=MOMENT,
        )
    ]
    payments = [_receipt(1500, reference="TRX-9")]

    page = _render(sample_invoice(), credits=credits, payments=payments)

    assert "CN-NORTH-2026-00001" in page
    assert "TRX-9" in page
    assert "Balance due" in page
    assert "$25.00" in page


def test_a_settled_invoice_shows_nothing_due() -> None:
    payments = [_receipt(5000)]

    page = _render(sample_invoice(status="paid"), payments=payments)

    assert "Balance due" in page
    assert "$0.00" in page


def test_a_carrier_without_an_email_leaves_the_contact_line_out() -> None:
    page = _render(sample_invoice(), carrier=sample_carrier(contact_email=None))

    assert "Contact" not in page


@pytest.mark.parametrize("status", ["draft", "issued", "paid"])
def test_the_status_is_printed_as_it_stands(status: str) -> None:
    assert status in _render(sample_invoice(status=status))


def test_a_voided_invoice_prints_a_zero_balance() -> None:
    page = _render(sample_invoice(status="void"))

    assert "$0.00" in page.split("Balance due")[1]


def _advice(reference: str, amount_cents: int, applied_cents: int, unapplied_cents: int):
    """One cheque on the sample carrier, with a single invoice against it."""

    return Remittance(
        payment_id=f"pay_{reference}",
        reference=reference,
        received_at=MOMENT,
        amount_cents=amount_cents,
        lines=(
            RemittanceLine(
                number=f"NORTH-{reference}",
                invoice_total_cents=applied_cents,
                applied_cents=applied_cents,
                still_owed_cents=0,
            ),
        ),
        unapplied_cents=unapplied_cents,
    )


def test_a_carrier_summary_adds_the_cheques_it_lists() -> None:
    page = render_carrier_remittance(
        [_advice("CHQ-1", 6000, 5000, 1000), _advice("CHQ-2", 2000, 2000, 0)],
        facility=sample_facility(),
        carrier=sample_carrier(),
        window="2026-03-01 to 2026-03-31",
    )

    assert "REMITTANCE SUMMARY" in page
    assert "CHQ-1" in page and "CHQ-2" in page
    assert "$80.00" in page
    assert "$70.00" in page
    assert "$10.00" in page
    assert all(len(line) <= WIDTH for line in page.splitlines())


def test_a_carrier_summary_says_so_when_nothing_arrived() -> None:
    page = render_carrier_remittance(
        [],
        facility=sample_facility(),
        carrier=sample_carrier(),
        window="2026-03-01 to 2026-03-31",
    )

    assert "no money arrived from this carrier in this window" in page
    assert all(len(line) <= WIDTH for line in page.splitlines())
