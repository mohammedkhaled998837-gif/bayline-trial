"""The helpers the end-to-end command tests share.

`test_cli.py` is about behaviour: what a command prints, what it exits with and
what it leaves in the database. The builders that get a site to the point where
that behaviour can be observed - a facility, a carrier, a contract, a booked
visit, an issued invoice - live here so a second module can use them without
importing a test module to reach them.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

from bayline.cli.app import main


def run(argv: list[str]) -> tuple[int, str, str]:
    """Run one command and return its status and captured streams."""

    out, err = io.StringIO(), io.StringIO()
    status = main(argv, out=out, err=err)
    return status, out.getvalue(), err.getvalue()


def add_door(site: Path, facility_id: str, *, code: str = "DOCK-1", kind: str = "dock") -> str:
    """Register a door through the CLI and return its identifier."""

    arguments = [
        "--json",
        "door",
        "add",
        "--facility",
        facility_id,
        "--code",
        code,
        "--kind",
        kind,
        "--trailer-limit-ft",
        "53",
    ]
    _, out, _ = cli(site, *arguments)
    return json.loads(out)["id"]


def correct_departure(
    site: Path, facility_id: str, carrier_id: str, at: str, *, trailer: str = "TRL-1"
) -> tuple[int, str, str]:
    """Record the true departure for a trailer whose first one was wrong."""

    return cli(
        site,
        "gate",
        "correct",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--trailer",
        trailer,
        "--at",
        at,
    )


def arrived_site(site: Path) -> tuple[str, str, str]:
    """A facility, a carrier and an appointment whose trailer has arrived."""

    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    appointment_id = book(site, facility_id, carrier_id, door_id=door_id)
    cli(site, "appointment", "advance", "--id", appointment_id, "--status", "confirmed")
    gate(
        site,
        facility_id,
        carrier_id,
        "arrival",
        "2026-03-02T10:00:00",
        appointment_id=appointment_id,
    )
    return facility_id, carrier_id, appointment_id


def statement_for(
    site: Path, carrier_id: str, *, out: Path | None = None, as_json: bool = False
) -> tuple[int, str, str]:
    """One carrier's statement over the window every money test uses."""

    arguments = [
        "report",
        "statement",
        "--carrier",
        carrier_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2027-07-01T00:00:00",
    ]
    if out is not None:
        arguments += ["--out", str(out)]
    return cli(site, *(["--json"] if as_json else []), *arguments)


def remind(
    site: Path, facility_id: str, as_of: str, *, out: Path | None = None, as_json: bool = False
) -> tuple[int, str, str]:
    """Write (or preview) the overdue letters for one facility."""

    arguments = ["invoice", "remind", "--facility", facility_id, "--as-of", as_of]
    if out is not None:
        arguments += ["--out", str(out)]
    return cli(site, *(["--json"] if as_json else []), *arguments)


def billable_site(site: Path) -> tuple[str, str, str]:
    """A facility with a contract, a completed visit and an issued invoice."""

    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    return facility_id, carrier_id, issued_invoice(site, facility_id, carrier_id, door_id)


def draft_invoice(
    site: Path,
    facility_id: str,
    carrier_id: str,
    *,
    dry_run: bool = False,
    tax_bps: str | None = None,
) -> tuple[int, str]:
    """Draft the March invoice for one facility and carrier pair."""

    extra = ["--dry-run"] if dry_run else []
    if tax_bps is not None:
        extra += ["--tax-bps", tax_bps]
    status, out, _ = cli(
        site,
        "--json",
        "invoice",
        "draft",
        *site_flags(facility_id, carrier_id),
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
        *extra,
    )
    return status, out


def issued_invoice(
    site: Path, facility_id: str, carrier_id: str, door_id: str, *, tax_bps: str | None = None
) -> str:
    """Book a completed visit, draft the invoice for it and issue it."""

    appointment_id = book(site, facility_id, carrier_id, door_id=door_id)
    for status in ("confirmed", "checked_in"):
        cli(site, "appointment", "advance", "--id", appointment_id, "--status", status)
    for kind, at in (
        ("arrival", "2026-03-02T10:00:00"),
        ("departure", "2026-03-03T12:00:00"),
    ):
        record_gate(site, facility_id, carrier_id, kind=kind, at=at, appointment_id=appointment_id)
    _, out = draft_invoice(site, facility_id, carrier_id, tax_bps=tax_bps)
    invoice_id = json.loads(out)["id"]
    cli(site, "invoice", "issue", "--id", invoice_id)
    return invoice_id


def add_contract(site: Path, facility_id: str, carrier_id: str, *, cap: str | None = None) -> str:
    """Draft and activate a standard contract through the CLI, optionally capped."""

    arguments = [
        "--json",
        "contract",
        "add",
        *site_flags(facility_id, carrier_id),
        "--code",
        "STD",
        "--from",
        "2026-02-01T00:00:00",
        "--free-minutes",
        "120",
        "--per-diem",
        "50.00",
        "--increment-minutes",
        "1440",
    ]
    if cap is not None:
        arguments += ["--max-per-diem", cap]
    _, out, _ = cli(site, *arguments)
    contract_id = json.loads(out)["id"]
    cli(site, "contract", "activate", "--id", contract_id)
    return contract_id


def book_attempt(
    site: Path,
    facility_id: str,
    carrier_id: str,
    *,
    door_id: str | None = None,
    start: str = "2026-03-02T10:00:00",
    end: str = "2026-03-02T11:00:00",
    zone: str | None = None,
) -> tuple[int, str, str]:
    """Try to book a live appointment and report exactly what the CLI said."""

    arguments = ["--json"]
    if zone is not None:
        arguments.extend(["--timezone", zone])
    arguments.extend(
        [
            "appointment",
            "add",
            *site_flags(facility_id, carrier_id),
            "--kind",
            "live",
            "--start",
            start,
            "--end",
            end,
            "--allow-past",
        ]
    )
    if door_id is not None:
        arguments.extend(["--door", door_id])
    return cli(site, *arguments)


def book(
    site: Path,
    facility_id: str,
    carrier_id: str,
    *,
    door_id: str | None = None,
    zone: str | None = None,
) -> str:
    """Book the standard live appointment through the CLI and return its identifier."""

    _, out, _ = book_attempt(site, facility_id, carrier_id, door_id=door_id, zone=zone)
    return json.loads(out)["id"]


def record_gate(
    site: Path,
    facility_id: str,
    carrier_id: str,
    *,
    trailer: str = "TRL-1",
    kind: str,
    at: str,
    appointment_id: str | None = None,
    zone: str | None = None,
) -> tuple[int, str, str]:
    """Record a gate event through the CLI."""

    arguments = [
        *(["--timezone", zone] if zone is not None else []),
        "gate",
        "record",
        *site_flags(facility_id, carrier_id),
        "--trailer",
        trailer,
        "--kind",
        kind,
        "--at",
        at,
    ]
    if appointment_id is not None:
        arguments.extend(["--appointment", appointment_id])
    return cli(site, *arguments)


def cli(site: Path, *args: str) -> tuple[int, str, str]:
    """Run one command against the test database."""

    return run(["--db", str(site), *args])


def set_hours(site: Path, facility_id: str, *windows: str) -> None:
    """Replace a facility's opening hours with the windows given."""

    arguments = ["facility", "hours", "set", "--id", facility_id]
    for window in windows:
        arguments += ["--window", window]
    status, _, err = cli(site, *arguments)
    assert status == 0, err


def book_at(
    site: Path,
    facility_id: str,
    carrier_id: str,
    *,
    start: str,
    end: str,
    door_id: str | None = None,
    shipment_id: str | None = None,
    zone: str | None = None,
    as_json: bool = False,
) -> tuple[int, str, str]:
    """Book a live window at an exact time, optionally against a shipment."""

    arguments = [
        *(["--json"] if as_json else []),
        *(["--timezone", zone] if zone is not None else []),
        "appointment",
        "add",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--kind",
        "live",
        "--start",
        start,
        "--end",
        end,
        "--allow-past",
    ]
    if door_id is not None:
        arguments += ["--door", door_id]
    if shipment_id is not None:
        arguments += ["--shipment", shipment_id]
    return cli(site, *arguments)


def book_and_advance(
    site: Path,
    facility_id: str,
    carrier_id: str,
    status: str = "confirmed",
    *,
    door_id: str | None = None,
    start: str = "2026-03-02T10:00:00",
    end: str = "2026-03-02T11:00:00",
    zone: str | None = None,
) -> str:
    """Book a window, move it to ``status``, and return the appointment id."""

    code, out, err = book_at(
        site,
        facility_id,
        carrier_id,
        door_id=door_id,
        start=start,
        end=end,
        zone=zone,
        as_json=True,
    )
    assert code == 0, err
    appointment_id = json.loads(out)["id"]
    cli(site, "appointment", "advance", "--id", appointment_id, "--status", status)
    return appointment_id


def site_ids(site: Path) -> tuple[str, str]:
    """Create the facility and carrier nearly every CLI test starts from."""

    return add_facility(site), add_carrier(site)


def facility_arguments(code: str) -> list[str]:
    """The facility options the CLI tests send again and again."""

    return ["facility", "add", "--code", code, "--name", "North Yard", "--timezone", "Africa/Cairo"]


def add_facility(site: Path, *, code: str = "NORTH", zone: str = "Africa/Cairo") -> str:
    """Create a facility through the CLI and return its identifier."""

    _, out, _ = cli(
        site,
        "--json",
        "facility",
        "add",
        "--code",
        code,
        "--name",
        f"{code.title()} Yard",
        "--timezone",
        zone,
    )
    return json.loads(out)["id"]


def gate(
    site: Path,
    facility_id: str,
    carrier_id: str,
    kind: str,
    at: str,
    *,
    appointment_id: str | None = None,
) -> tuple[int, str, str]:
    """Record a gate event for the standard trailer, short enough to read in one line."""

    return record_gate(
        site, facility_id, carrier_id, kind=kind, at=at, appointment_id=appointment_id
    )


def slots_arguments(
    facility_id: str, *, day: str, duration: str = "60", as_of: str | None = None
) -> list[str]:
    """The arguments a free-window search takes, shared by the tests that ask one."""

    arguments = [
        "appointment",
        "slots",
        "--facility",
        facility_id,
        "--date",
        day,
        "--duration",
        duration,
    ]
    if as_of is not None:
        arguments += ["--as-of", as_of]
    return arguments


def site_flags(facility_id: str, carrier_id: str) -> list[str]:
    """The facility and carrier options that every booking-shaped command needs."""

    return ["--facility", facility_id, "--carrier", carrier_id]


def add_carrier(site: Path, *, code: str = "ACME") -> str:
    """Create a carrier through the CLI and return its identifier."""

    _, out, _ = cli(site, "--json", "carrier", "add", "--code", code, "--name", code)
    return json.loads(out)["id"]


def add_template(
    site: Path,
    facility_id: str,
    carrier_id: str,
    *,
    start: str = "540",
    duration: str = "60",
    weekday: str = "1",
    kind: str = "live",
    door_id: str | None = None,
    as_json: bool = False,
) -> tuple[int, str, str]:
    """Register a weekly booking through the CLI and return the run."""

    arguments = [
        "template",
        "add",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--kind",
        kind,
        "--weekday",
        weekday,
        "--start",
        start,
        "--duration",
        duration,
    ]
    if door_id is not None:
        arguments += ["--door", door_id]
    return cli(site, *(["--json"] if as_json else []), *arguments)


def receive(site: Path, invoice_id: str, amount: str, *, reference: str | None = None) -> dict:
    """Record money against an invoice through the CLI and return the receipt."""

    arguments = ["--json", "payment", "receive", "--invoice", invoice_id, "--amount", amount]
    if reference is not None:
        arguments += ["--reference", reference]
    status, out, err = cli(site, *arguments)
    assert status == 0, err
    return json.loads(out)


def allocate(site: Path, receipt_id: str, invoice_id: str, amount: str) -> tuple[int, str]:
    """Apply part of a receipt to an invoice through the CLI."""

    status, out, _ = cli(
        site,
        "--json",
        "payment",
        "allocate",
        "--id",
        receipt_id,
        "--invoice",
        invoice_id,
        "--amount",
        amount,
    )
    return status, out


def add_credit(site: Path, invoice_id: str, amount: str, *, reason: str = "goodwill") -> dict:
    """Raise a credit note through the CLI and return it."""

    status, out, err = cli(
        site,
        "--json",
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        amount,
        "--reason",
        reason,
    )
    assert status == 0, err
    return json.loads(out)


def aging_total(site: Path, facility_id: str, as_of: str = "2027-06-01T00:00:00") -> int:
    """What the aging report says is still owed at one facility."""

    status, out, err = cli(
        site, "--json", "report", "aging", "--facility", facility_id, "--as-of", as_of
    )
    assert status == 0, err
    return sum(bucket["total_cents"] for bucket in json.loads(out))
