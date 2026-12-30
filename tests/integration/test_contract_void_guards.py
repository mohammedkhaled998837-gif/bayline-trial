"""Terms that already priced a month cannot be withdrawn.

An issued invoice is the record of what a carrier was charged under a contract. Voiding
that contract afterwards leaves the bill and the terms behind it disagreeing, with
nothing to point at when the carrier asks. The terms stay; a new contract covers what
comes next.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import arrived_site, cli, record_gate


def site_with_terms(site: Path) -> tuple[str, str, str]:
    """A facility, a carrier and an active contract, with one trailer that arrived."""

    facility_id, carrier_id, _appointment_id = arrived_site(site)
    status, _, err = record_gate(
        site, facility_id, carrier_id, kind="departure", at="2026-03-03T10:00:00"
    )
    assert status == 0, err
    _, out, _ = cli(site, "--json", "contract", "list", "--facility", facility_id)
    return facility_id, carrier_id, out.split('"id": "')[1].split('"')[0]


def test_terms_that_priced_an_invoice_cannot_be_voided(site: Path) -> None:
    facility_id, carrier_id, contract_id = site_with_terms(site)
    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "draft",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
    )
    assert status == 0, err
    invoice_id = out.split('"id": "')[1].split('"')[0]
    status, _, err = cli(site, "invoice", "issue", "--id", invoice_id)
    assert status == 0, err

    status, _, err = cli(site, "contract", "void", "--id", contract_id)

    assert status == 1
    assert "has already priced invoice" in err
    assert "add a contract for the terms that follow" in err


def test_terms_that_billed_nothing_are_voided(site: Path) -> None:
    _facility_id, _carrier_id, contract_id = site_with_terms(site)

    status, _, err = cli(site, "contract", "void", "--id", contract_id)

    assert status == 0, err
