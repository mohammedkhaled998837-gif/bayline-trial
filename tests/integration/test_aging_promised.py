"""The aging bands and the money a carrier promised to pay on them.

A promise does not move the balance, so the band's outstanding figure already holds it. What
the band adds is how much of that money the site is waiting on a date for, which is the
difference between a chase call and a waiting call.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli
from tests.support import payload

AS_OF = "2027-06-01T00:00:00"


def test_the_aging_bands_name_the_money_a_carrier_promised(site: Path) -> None:
    """The promise is inside the outstanding figure, and the band says how much of it."""

    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(
        site,
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--for",
        "2030-01-15",
    )
    assert status == 0, err

    status, out, err = cli(
        site,
        "--json",
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        "2027-06-01T00:00:00",
    )

    assert status == 0, err
    bands = payload(out)
    assert sum(band["total_cents"] for band in bands) == 5000  # type: ignore[index]
    assert sum(band["promised_cents"] for band in bands) == 2000  # type: ignore[index]


def test_a_band_with_no_promise_reports_nothing_promised(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "--json",
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        "2027-06-01T00:00:00",
    )

    assert status == 0, err
    assert all(band["promised_cents"] == 0 for band in payload(out))  # type: ignore[index]


def test_the_per_carrier_bands_read_the_same_promised_money(site: Path) -> None:
    """The two views are one calculation, so the promised column cannot differ either."""

    facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(
        site,
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--for",
        "2030-01-15",
    )

    status, out, err = cli(
        site,
        "--json",
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        AS_OF,
        "--by-carrier",
    )

    assert status == 0, err
    carriers = payload(out)
    assert sum(band["promised_cents"] for band in carriers[0]["buckets"]) == 2000  # type: ignore[index]


def test_the_aging_page_names_the_promised_money_beside_the_bands(
    site: Path, tmp_path: Path
) -> None:
    """A collection call reads one page, so the page says what the table says."""

    facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(
        site,
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--for",
        "2030-01-15",
    )
    target = tmp_path / "aging.txt"

    status, _out, err = cli(
        site,
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        AS_OF,
        "--out",
        str(target),
    )

    assert status == 0, err
    page = target.read_text()
    assert "promised $20.00" in page
    assert "Of which promised" in page
    assert "$20.00" in page
