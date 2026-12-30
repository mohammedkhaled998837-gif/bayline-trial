"""One operator day at a dock, from the first booking to the month close.

The suites test one rule each. This runs the day a yard actually has: two carriers with capped
contracts, a trailer that arrives at half past eleven at night and leaves after midnight, the
March bill with tax, a dispute settled with a credit, a receipt applied to the bill, the
overdue letter and the month close. Then it asks the question a bookkeeper asks at six in the
evening: do all the surfaces that show money say the same thing, and is anything left dangling?

The site runs on Africa/Cairo, so a movement at 23:30 belongs to that day and one at 00:10
belongs to the next, and the reports have to agree with the people who worked those hours
rather than with UTC.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import (
    add_carrier,
    add_contract,
    add_door,
    add_facility,
    cli,
    record_gate,
    statement_for,
)
from tests.support import payload

ZONE = "Africa/Cairo"
ARRIVAL = "2026-03-02T23:30:00"
DEPARTURE = "2026-03-04T00:10:00"
AS_OF = "2027-06-01T09:00:00"
MARCH_START = "2026-03-01T00:00:00"
MARCH_END = "2026-04-01T00:00:00"


def _site(site: Path) -> tuple[str, str, str]:
    """A yard with two carriers on capped contracts, and a door they book."""

    facility_id = add_facility(site, code="ALX", zone=ZONE)
    first = add_carrier(site, code="NILE")
    second = add_carrier(site, code="DELTA")
    for carrier_id in (first, second):
        add_contract(site, facility_id, carrier_id, cap="900.00")
    return facility_id, first, add_door(site, facility_id)


def _visit(site: Path, facility_id: str, carrier_id: str, door_id: str, trailer: str) -> None:
    """Book, confirm, check in, arrive and leave: one trailer through the gate."""

    status, out, err = cli(
        site,
        "--json",
        "appointment",
        "add",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--kind",
        "live",
        "--start",
        "2026-03-02T22:00:00",
        "--end",
        "2026-03-02T23:00:00",
        "--door",
        door_id,
        "--allow-past",
    )
    assert status == 0, err
    appointment_id = str(payload(out)["id"])
    for state in ("confirmed", "checked_in"):
        status, _out, err = cli(
            site, "appointment", "advance", "--id", appointment_id, "--status", state
        )
        assert status == 0, err
    for kind, at in (("arrival", ARRIVAL), ("departure", DEPARTURE)):
        status, _out, err = record_gate(
            site,
            facility_id,
            carrier_id,
            trailer=trailer,
            kind=kind,
            at=at,
            appointment_id=appointment_id,
        )
        assert status == 0, err


def _bill(site: Path, facility_id: str, carrier_id: str) -> str:
    """Draft the March bill with the site's tax and issue it."""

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
        MARCH_START,
        "--end",
        MARCH_END,
        "--tax-bps",
        "1400",
    )
    assert status == 0, err
    invoice_id = str(payload(out)["id"])
    status, _out, err = cli(site, "invoice", "issue", "--id", invoice_id)
    assert status == 0, err
    return invoice_id


def _billed_in_the_site_month(site: Path, facility_id: str, invoice_id: str) -> None:
    """The bill carries tax, and the visit that left at 00:10 is billed in March."""

    shown = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert shown["subtotal_cents"] > 0
    assert shown["tax_cents"] == shown["subtotal_cents"] * 14 // 100  # type: ignore[operator]
    assert shown["status"] == "issued"

    status, out, err = cli(
        site,
        "--json",
        "report",
        "detention",
        "--facility",
        facility_id,
        "--start",
        MARCH_START,
        "--end",
        MARCH_END,
        "--by-month",
    )
    assert status == 0, err
    months = payload(out)
    assert [month["month_start"] for month in months] == ["2026-03-01"]  # type: ignore[index]
    assert months[0]["total_cents"] == shown["subtotal_cents"]  # type: ignore[index]


def _disputed_and_paid(site: Path, invoice_id: str) -> None:
    """A dispute settled with a credit, then a receipt applied to the rest."""

    status, out, err = cli(
        site,
        "--json",
        "dispute",
        "open",
        "--invoice",
        invoice_id,
        "--reason",
        "gate log says 22:40",
    )
    assert status == 0, err
    status, _out, err = cli(
        site,
        "dispute",
        "accept",
        "--id",
        str(payload(out)["id"]),
        "--credit",
        "15.00",
        "--note",
        "gate log",
    )
    assert status == 0, err

    status, out, err = cli(
        site,
        "--json",
        "payment",
        "receive",
        "--invoice",
        invoice_id,
        "--amount",
        "30.00",
        "--reference",
        "NILE-REM-0326",
    )
    assert status == 0, err
    status, _out, err = cli(
        site,
        "payment",
        "allocate",
        "--id",
        str(payload(out)["id"]),
        "--invoice",
        invoice_id,
        "--amount",
        "30.00",
    )
    assert status == 0, err


def _letter_names_one_carrier(site: Path, facility_id: str, tmp_path: Path) -> None:
    """The carrier that was billed is on the letter; the one that booked nothing is not."""

    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "remind",
        "--facility",
        facility_id,
        "--as-of",
        AS_OF,
        "--out",
        str(tmp_path / "letters"),
    )
    assert status == 0, err
    letters = payload(out)["letters"]
    assert len(letters) == 1  # type: ignore[arg-type]
    assert letters[0]["carrier"] == "NILE"  # type: ignore[index]


def _surfaces_agree(
    site: Path, facility_id: str, carrier_id: str, invoice_id: str, tmp_path: Path
) -> None:
    """The invoice page, the statement, the table, the CSV and the page are one number."""

    owed = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])[
        "outstanding_cents"
    ]
    statement = payload(statement_for(site, carrier_id, as_json=True)[1])
    assert statement["closing_balance_cents"] == owed  # type: ignore[index]

    status, out, err = cli(
        site, "--json", "report", "aging", "--facility", facility_id, "--as-of", AS_OF
    )
    assert status == 0, err
    assert sum(band["total_cents"] for band in payload(out)) == owed  # type: ignore[index]

    export = tmp_path / "aging.csv"
    status, _out, err = cli(
        site, "export", "aging", "--facility", facility_id, "--as-of", AS_OF, "--out", str(export)
    )
    assert status == 0, err
    rows = export.read_text().splitlines()[1:]
    assert sum(int(row.split(",")[3]) for row in rows) == owed

    page = tmp_path / "aging.txt"
    status, _out, err = cli(
        site, "report", "aging", "--facility", facility_id, "--as-of", AS_OF, "--out", str(page)
    )
    assert status == 0, err
    assert "OUTSTANDING BY AGE" in page.read_text()


def _nothing_is_dangling(site: Path, facility_id: str) -> None:
    """No rule broken, no visit unbilled, no receipt holding money it never applied."""

    found = payload(cli(site, "--json", "money", "check")[1])
    assert found["problems"] == 0, found

    status, out, err = cli(
        site,
        "--json",
        "report",
        "unbilled",
        "--facility",
        facility_id,
        "--start",
        MARCH_START,
        "--end",
        MARCH_END,
    )
    assert status == 0, err
    assert payload(out) == []

    status, out, err = cli(site, "--json", "payment", "unapplied", "--facility", facility_id)
    assert status == 0, err
    assert payload(out)["total_cents"] == 0  # type: ignore[index]


def test_a_full_operator_day_closes_its_books(site: Path, tmp_path: Path) -> None:
    facility_id, nile, door_id = _site(site)
    _visit(site, facility_id, nile, door_id, "NILE-4471")
    invoice_id = _bill(site, facility_id, nile)

    _billed_in_the_site_month(site, facility_id, invoice_id)
    _disputed_and_paid(site, invoice_id)
    _letter_names_one_carrier(site, facility_id, tmp_path)
    _surfaces_agree(site, facility_id, nile, invoice_id, tmp_path)
    _nothing_is_dangling(site, facility_id)


def test_the_month_close_writes_the_day_into_its_folder(site: Path, tmp_path: Path) -> None:
    """The close is the document the day ends with, and it carries the same money."""

    facility_id, nile, door_id = _site(site)
    _visit(site, facility_id, nile, door_id, "NILE-9002")
    invoice_id = _bill(site, facility_id, nile)
    owed = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])[
        "outstanding_cents"
    ]
    target = tmp_path / "close"

    status, out, err = cli(
        site,
        "--json",
        "report",
        "close",
        "--facility",
        facility_id,
        "--month",
        "2026-12",
        "--out",
        str(target),
    )

    assert status == 0, err
    assert payload(out)["outstanding_cents"] == owed  # type: ignore[index]
    assert "2026-12-31" in (target / "cover.txt").read_text()
