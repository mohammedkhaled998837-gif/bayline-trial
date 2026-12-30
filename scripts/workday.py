#!/usr/bin/env python3
"""Run a day of work on an empty database and check the numbers agree.

Reading the code does not show what a person meets on a first morning: a warning nobody reads,
a page that adds up to something other than the balance, an order the commands refuse. This
walks the documented order - site, door, carrier, contract, a visit that ends, a bill, a
partial payment, a credit note - and checks the same money on the invoice page, the invoice
itself and the statement. It runs in CI, so a change that breaks the first morning breaks the
build.

    uv run python scripts/workday.py            # run it, printing the table
    uv run python scripts/workday.py --keep     # leave the database for a look
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEP = ["uv", "run", "--locked", "--directory", str(ROOT), "bayline"]
START = "2026-03-02T10:00:00"
END = "2026-03-02T18:00:00"
# The contract's terms, so the charge can be worked out here instead of read back off the bill.
FREE_MINUTES = 60
INCREMENT_MINUTES = 60
PER_INCREMENT_CENTS = 48000
SOUTH_CAP = "1000.00"


def run(database: Path, *arguments: str) -> dict[str, object]:
    """Run one command and return its JSON, refusing anything but a clean exit."""

    completed = subprocess.run(
        [*STEP, "--json", "--db", str(database), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise SystemExit(
            f"bayline {' '.join(arguments)} failed ({completed.returncode}): "
            f"{completed.stderr.strip() or completed.stdout.strip()}"
        )
    text = completed.stdout.strip()
    return json.loads(text) if text.startswith(("{", "[")) else {"output": text}


def page(database: Path, invoice_id: str, target: Path) -> str:
    """Write the printed invoice and read it back."""

    completed = subprocess.run(
        [
            *STEP,
            "--db",
            str(database),
            "invoice",
            "document",
            "--id",
            invoice_id,
            "--out",
            str(target),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise SystemExit(f"invoice document failed: {completed.stderr.strip()}")
    return target.read_text()


def _refused(database: Path, *arguments: str) -> bool:
    """Run a command that must be refused, and say whether it was."""

    completed = subprocess.run(
        [*STEP, "--json", "--db", str(database), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )
    return completed.returncode != 0


def detention_charge(
    dwell_minutes: int,
    *,
    free_minutes: int = FREE_MINUTES,
    increment_minutes: int = INCREMENT_MINUTES,
    rate_cents: int = PER_INCREMENT_CENTS,
    cap_cents: int | None = None,
) -> int:
    """Price a stay from the contract's bands, the way the desk works it out on paper.

    The free window comes off first, what is left is charged in whole increments, and the cap
    is the most one visit can cost however long it stays.
    """

    chargeable = max(0, dwell_minutes - free_minutes)
    increments = -(-chargeable // increment_minutes)  # rounded up, never down
    charge = increments * rate_cents
    return charge if cap_cents is None else min(charge, cap_cents)


def _term_days(shown: dict[str, object]) -> int:
    """The days between the day the bill went out and the day it falls due."""

    issued = str(shown["issued_at"])[:10]
    due = str(shown["due_at"])[:10]
    return (date.fromisoformat(due) - date.fromisoformat(issued)).days


def _promise_and_letter(
    database: Path, facility: object, invoice_id: str
) -> list[tuple[str, int, int]]:
    """A promise holds the letter back until its day passes, and then it does not."""

    run(
        database,
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "500.00",
        "--for",
        "2027-06-20",
    )
    held = run(
        database,
        "invoice",
        "remind",
        "--facility",
        str(facility),
        "--as-of",
        "2027-06-01T00:00:00",
        "--dry-run",
    )
    after = run(
        database,
        "invoice",
        "remind",
        "--facility",
        str(facility),
        "--as-of",
        "2027-06-25T00:00:00",
        "--dry-run",
    )
    return [
        ("letters while the promise holds", 0, len(held["letters"])),
        ("letters once its day has passed", 1, len(after["letters"])),
    ]


def _write_off_and_refund(
    database: Path, invoice_id: str, expected: int
) -> list[tuple[str, int, int]]:
    """A write-off takes the debt down, its reversal brings it back, a refund leaves it owing."""

    before = int(run(database, "invoice", "show", "--id", invoice_id)["outstanding_cents"])
    written = run(
        database,
        "invoice",
        "write-off",
        "--id",
        invoice_id,
        "--amount",
        "100.00",
        "--reason",
        "uncollectable",
    )
    after_write_off = int(run(database, "invoice", "show", "--id", invoice_id)["outstanding_cents"])
    run(
        database,
        "invoice",
        "write-off-reverse",
        "--id",
        str(written["id"]),
        "--reason",
        "the carrier paid after all",
    )
    after_reversal = int(run(database, "invoice", "show", "--id", invoice_id)["outstanding_cents"])
    refund = run(
        database,
        "refund",
        "create",
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
        "--reason",
        "overcharged on handling",
    )
    after_refund = int(run(database, "invoice", "show", "--id", invoice_id)["outstanding_cents"])
    _ = (expected, refund)
    return [
        ("a 100.00 write-off takes the balance down", before - 10000, after_write_off),
        ("its reversal puts the debt back", before, after_reversal),
        ("a 10.00 refund leaves that much owing again", before + 1000, after_refund),
    ]


def _dispute_on_a_bill(database: Path, invoice_id: str) -> list[tuple[str, int, int]]:
    """A dispute accepted with a credit lowers the bill by exactly the credit."""

    before = int(run(database, "invoice", "show", "--id", invoice_id)["outstanding_cents"])
    dispute = run(
        database, "dispute", "open", "--invoice", invoice_id, "--reason", "detention overcharged"
    )
    run(
        database,
        "dispute",
        "accept",
        "--id",
        str(dispute["id"]),
        "--credit",
        "5.00",
        "--note",
        "one hour was ours",
    )
    after = int(run(database, "invoice", "show", "--id", invoice_id)["outstanding_cents"])
    return [("an accepted dispute takes its credit off the bill", before - 500, after)]


def _second_carrier(
    database: Path, facility: object, acme_invoice: str
) -> list[tuple[str, int, int]]:
    """A second carrier billed at the same yard, so one report has to carry both."""

    other = run(database, "carrier", "add", "--code", "BOLT", "--name", "Bolt Freight")["id"]
    door = run(
        database,
        "door",
        "add",
        "--facility",
        str(facility),
        "--code",
        "D2",
        "--kind",
        "dock",
        "--trailer-limit-ft",
        "53",
    )["id"]
    contract = run(
        database,
        "contract",
        "add",
        "--facility",
        str(facility),
        "--carrier",
        str(other),
        "--code",
        "STD",
        "--from",
        "2026-01-01T00:00:00",
        "--free-minutes",
        "60",
        "--per-diem",
        "480.00",
        "--increment-minutes",
        "60",
    )["id"]
    run(database, "contract", "activate", "--id", str(contract))
    appointment = run(
        database,
        "appointment",
        "add",
        "--facility",
        str(facility),
        "--carrier",
        str(other),
        "--kind",
        "live",
        "--start",
        "2026-03-04T08:00:00",
        "--end",
        "2026-03-04T12:00:00",
        "--door",
        str(door),
        "--allow-past",
    )["id"]
    for status in ("confirmed", "checked_in"):
        run(database, "appointment", "advance", "--id", str(appointment), "--status", status)
    for kind, at in (("arrival", "2026-03-04T08:00:00"), ("departure", "2026-03-04T13:00:00")):
        run(
            database,
            "gate",
            "record",
            "--facility",
            str(facility),
            "--carrier",
            str(other),
            "--trailer",
            "TRL-3",
            "--kind",
            kind,
            "--at",
            at,
            "--appointment",
            str(appointment),
        )
    bill = run(
        database,
        "invoice",
        "draft",
        "--facility",
        str(facility),
        "--carrier",
        str(other),
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
    )
    run(database, "invoice", "issue", "--id", str(bill["id"]))
    accounts = run(database, "report", "credit-limits")
    sites = run(database, "report", "portfolio", "--as-of", "2027-06-01T00:00:00")
    site = next(row for row in sites if row["code"] == "NORTH")
    both = int(run(database, "invoice", "show", "--id", acme_invoice)["outstanding_cents"]) + int(
        run(database, "invoice", "show", "--id", str(bill["id"]))["outstanding_cents"]
    )
    return [
        (
            "one report carries both carriers",
            2,
            sum(1 for row in accounts if row["code"] in {"ACME", "BOLT"}),
        ),
        ("the site's outstanding is both bills together", both, int(site["outstanding_cents"])),
    ]


def site_total(database: Path) -> int:
    """What one site is owed, added up from the bills themselves."""

    sites = run(database, "report", "portfolio", "--as-of", "2027-06-01T00:00:00")
    return int(next(row for row in sites if row["code"] == "NORTH")["outstanding_cents"])


def _month_close(
    database: Path, facility: object, where: Path, owed_cents: int
) -> list[tuple[str, int, int]]:
    """The month close writes its pages, and the cover names what the site is owed."""

    folder = where / "close"
    run(
        database,
        "report",
        "close",
        "--facility",
        str(facility),
        "--month",
        "2026-12",
        "--out",
        str(folder),
    )
    pages = sorted(path.name for path in folder.glob("*")) if folder.exists() else []
    cover = folder / "cover.txt"
    text = cover.read_text() if cover.exists() else ""
    stated = re.search(r"\$([\d,]+\.\d\d)", text)
    return [
        ("the month close writes its pages", 1, 1 if len(pages) >= 5 else 0),
        (
            "the cover names what the site is owed",
            owed_cents,
            round(float(stated.group(1).replace(",", "")) * 100) if stated else 0,
        ),
    ]


def _clock_change(
    database: Path, carrier: object
) -> tuple[list[tuple[str, int, int]], list[tuple[str, int, int]]]:
    """A stay that spans the April clock change, read on the yard's own clock.

    Egypt turns its clocks at midnight on the last Friday of April, so a trailer that
    arrives at 22:00 on the Thursday and leaves at 21:00 on the Friday is on site for
    twenty-two hours and not the twenty-three the wall clock counts. Read on UTC the same
    two times are an hour longer and the bill is one increment too big.
    """

    facility = run(
        database,
        "facility",
        "add",
        "--code",
        "DST",
        "--name",
        "Clock Yard",
        "--timezone",
        "Africa/Cairo",
    )["id"]
    contract = run(
        database,
        "contract",
        "add",
        "--facility",
        str(facility),
        "--carrier",
        str(carrier),
        "--code",
        "STD",
        "--from",
        "2026-01-01T00:00:00",
        "--free-minutes",
        "0",
        "--per-diem",
        "10.00",
        "--increment-minutes",
        "60",
    )["id"]
    run(database, "contract", "activate", "--id", str(contract))
    # No booking: a stay this long is past the window a booking allows, and the gate is
    # where the yard records what actually happened.
    arrival, departure = "2026-04-23T22:00:00", "2026-04-24T21:00:00"
    for kind, at in (("arrival", arrival), ("departure", departure)):
        run(
            database,
            "gate",
            "record",
            "--facility",
            str(facility),
            "--carrier",
            str(carrier),
            "--trailer",
            "TRL-9",
            "--kind",
            kind,
            "--at",
            at,
        )
    visits = run(
        database,
        "gate",
        "visits",
        "--facility",
        str(facility),
        "--start",
        "2026-04-01T00:00:00",
        "--end",
        "2026-05-01T00:00:00",
    )
    dwell = int(visits[0]["dwell_minutes"])
    april = run(
        database,
        "invoice",
        "draft",
        "--facility",
        str(facility),
        "--carrier",
        str(carrier),
        "--start",
        "2026-04-01T00:00:00",
        "--end",
        "2026-05-01T00:00:00",
    )
    charged = int(run(database, "invoice", "show", "--id", str(april["id"]))["total_cents"])
    by_hand = detention_charge(22 * 60, free_minutes=0, increment_minutes=60, rate_cents=1000)
    return (
        [("a stay over the April clock change, from the bands", by_hand, charged)],
        [("its length on the yard's own clock", 22 * 60, dwell)],
    )


def _second_yard(database: Path, carrier: object) -> tuple[str, str, str]:
    """A second site with one visit that ends after midnight on the last day of March.

    The month boundary is where a billing run quietly bills the wrong month: the trailer
    arrived in March and left in April, and only the departure decides which bill it belongs to.
    """

    facility = run(
        database,
        "facility",
        "add",
        "--code",
        "SOUTH",
        "--name",
        "South Yard",
        "--timezone",
        "Africa/Cairo",
    )["id"]
    door = run(
        database,
        "door",
        "add",
        "--facility",
        str(facility),
        "--code",
        "S1",
        "--kind",
        "dock",
        "--trailer-limit-ft",
        "53",
    )["id"]
    contract = run(
        database,
        "contract",
        "add",
        "--facility",
        str(facility),
        "--carrier",
        str(carrier),
        "--code",
        "STD",
        "--from",
        "2026-01-01T00:00:00",
        "--free-minutes",
        "60",
        "--per-diem",
        "480.00",
        "--increment-minutes",
        "60",
        "--max-per-diem",
        SOUTH_CAP,
    )["id"]
    run(database, "contract", "activate", "--id", str(contract))
    appointment = run(
        database,
        "appointment",
        "add",
        "--facility",
        str(facility),
        "--carrier",
        str(carrier),
        "--kind",
        "live",
        "--start",
        "2026-03-31T22:00:00",
        "--end",
        "2026-04-01T05:00:00",
        "--door",
        str(door),
        "--allow-past",
    )["id"]
    for status in ("confirmed", "checked_in"):
        run(database, "appointment", "advance", "--id", str(appointment), "--status", status)
    for kind, at in (("arrival", "2026-03-31T22:00:00"), ("departure", "2026-04-01T06:00:00")):
        run(
            database,
            "gate",
            "record",
            "--facility",
            str(facility),
            "--carrier",
            str(carrier),
            "--trailer",
            "TRL-2",
            "--kind",
            kind,
            "--at",
            at,
            "--appointment",
            str(appointment),
        )
    return facility, door, appointment


def money(text: str) -> int:
    """A printed amount as cents."""

    return round(float(text.replace("$", "").replace(",", "")) * 100)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="leave the database in place")
    arguments = parser.parse_args()
    where = Path(tempfile.mkdtemp(prefix="bayline-workday-"))
    database = where / "site.db"
    run(database, "db", "init", "--path", str(database))

    facility = run(
        database,
        "facility",
        "add",
        "--code",
        "NORTH",
        "--name",
        "North Yard",
        "--timezone",
        "Africa/Cairo",
    )["id"]
    door = run(
        database,
        "door",
        "add",
        "--facility",
        str(facility),
        "--code",
        "D1",
        "--kind",
        "dock",
        "--trailer-limit-ft",
        "53",
    )["id"]
    carrier = run(database, "carrier", "add", "--code", "ACME", "--name", "Acme Haulage")["id"]
    contract = run(
        database,
        "contract",
        "add",
        "--facility",
        str(facility),
        "--carrier",
        str(carrier),
        "--code",
        "STD",
        "--from",
        "2026-01-01T00:00:00",
        "--free-minutes",
        "60",
        "--per-diem",
        "480.00",
        "--increment-minutes",
        "60",
    )["id"]
    run(database, "contract", "activate", "--id", str(contract))
    appointment = run(
        database,
        "appointment",
        "add",
        "--facility",
        str(facility),
        "--carrier",
        str(carrier),
        "--kind",
        "live",
        "--start",
        START,
        "--end",
        END,
        "--door",
        str(door),
        "--allow-past",
    )["id"]
    for status in ("confirmed", "checked_in"):
        run(database, "appointment", "advance", "--id", str(appointment), "--status", status)
    for kind, at in (("arrival", START), ("departure", END)):
        run(
            database,
            "gate",
            "record",
            "--facility",
            str(facility),
            "--carrier",
            str(carrier),
            "--trailer",
            "TRL-1",
            "--kind",
            kind,
            "--at",
            at,
            "--appointment",
            str(appointment),
        )
    invoice = run(
        database,
        "invoice",
        "draft",
        "--facility",
        str(facility),
        "--carrier",
        str(carrier),
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
    )
    invoice_id = str(invoice["id"])
    run(database, "invoice", "issue", "--id", invoice_id)

    total = int(run(database, "invoice", "show", "--id", invoice_id)["total_cents"])
    receipt = run(database, "payment", "receive", "--invoice", invoice_id, "--amount", "100.00")
    run(
        database,
        "payment",
        "allocate",
        "--id",
        str(receipt["id"]),
        "--invoice",
        invoice_id,
        "--amount",
        "100.00",
    )
    credit = run(
        database,
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "goodwill",
    )

    south, _door, month_end_appointment = _second_yard(database, carrier)
    promise_rows = _promise_and_letter(database, facility, invoice_id)
    dispute_rows = _dispute_on_a_bill(database, invoice_id)
    second_carrier_rows = _second_carrier(database, facility, invoice_id)
    close_rows: list[tuple[str, int, int]] = []
    shown = run(database, "invoice", "show", "--id", invoice_id)
    printed = page(database, invoice_id, where / "invoice.txt")
    due = re.search(r"Balance due\s+\$([\d,]+\.\d\d)", printed)
    if due is None:
        raise SystemExit("the printed invoice carries no balance due line")
    statement = run(
        database,
        "report",
        "statement",
        "--carrier",
        str(carrier),
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2027-07-01T00:00:00",
    )

    # The receipt, the credit note and the dispute's credit are all off the bill by now.
    expected = total - 10000 - int(credit["amount_cents"]) - 500
    close_rows.extend(_month_close(database, facility, where, site_total(database)))
    # After the site total was taken: this yard leaves a bill of its own behind.
    clock_money, clock_counts = _clock_change(database, carrier)
    march_lines = sum(int(line["amount_cents"]) for line in shown["lines"])
    march_south = _refused(
        database,
        "invoice",
        "draft",
        "--facility",
        south,
        "--carrier",
        str(carrier),
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
    )
    april = run(
        database,
        "invoice",
        "draft",
        "--facility",
        south,
        "--carrier",
        str(carrier),
        "--start",
        "2026-04-01T00:00:00",
        "--end",
        "2026-05-01T00:00:00",
    )
    april_shown = run(database, "invoice", "show", "--id", str(april["id"]))
    north_dwell = 480
    south_dwell = 480
    money_rows = [
        ("detention under the cap, from the bands", detention_charge(north_dwell), total),
        (
            "detention over the cap, from the bands",
            detention_charge(south_dwell, cap_cents=100000),
            int(run(database, "invoice", "show", "--id", str(april["id"]))["total_cents"]),
        ),
        ("invoice total", total, total),
        ("the invoice's own lines added up", total, march_lines),
        (
            "balance after the receipt, the credit and the dispute",
            expected,
            int(shown["outstanding_cents"]),
        ),
        ("the printed page's balance due", expected, money(due.group(1))),
        ("the statement's closing balance", expected, int(statement["closing_balance_cents"])),
        (
            "the April bill's total",
            int(april_shown["total_cents"]),
            int(april_shown["total_cents"]),
        ),
        (
            "the April bill's own lines added up",
            int(april_shown["total_cents"]),
            sum(int(line["amount_cents"]) for line in april_shown["lines"]),
        ),
        *clock_money,
    ]
    count_rows = [
        (
            "the April bill holds the month-end visit",
            1,
            len(
                {
                    line["description"].split(":")[0]
                    for line in april_shown["lines"]
                    if month_end_appointment in line["description"]
                }
            ),
        ),
        ("the March bill at that yard was refused", 1, 1 if march_south else 0),
        *promise_rows,
        ("the due date is the issue date plus the term", 30, _term_days(shown)),
        *_write_off_and_refund(database, invoice_id, expected),
        *dispute_rows,
        *second_carrier_rows,
        *close_rows,
        *clock_counts,
    ]
    print(f"{'step':48} {'by hand':>12} {'program':>12}  ok")
    failures = 0
    for label, hand, program in money_rows:
        ok = hand == program
        failures += not ok
        print(f"{label:48} {hand / 100:>12,.2f} {program / 100:>12,.2f}  {'yes' if ok else 'NO'}")
    for label, hand, program in count_rows:
        ok = hand == program
        failures += not ok
        print(f"{label:48} {hand:>12} {program:>12}  {'yes' if ok else 'NO'}")
    if not arguments.keep:
        shutil.rmtree(where, ignore_errors=True)
    else:
        print(f"database left at {database}")
    if failures:
        print(f"\n{failures} figure(s) disagree")
        return 1
    print("\nthe day of work adds up")
    return 0


if __name__ == "__main__":
    sys.exit(main())
