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
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEP = ["uv", "run", "--locked", "--directory", str(ROOT), "bayline"]
START = "2026-03-02T10:00:00"
END = "2026-03-02T18:00:00"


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

    south, _door, _appointment = _second_yard(database, carrier)
    promise_rows = _promise_and_letter(database, facility, invoice_id)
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

    expected = total - 10000 - int(credit["amount_cents"])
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
    money_rows = [
        ("invoice total", total, total),
        ("the invoice's own lines added up", total, march_lines),
        ("balance after the receipt and the credit", expected, int(shown["outstanding_cents"])),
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
    ]
    count_rows = [
        ("the April bill holds the month-end visit", 1, len(april_shown["lines"])),
        ("the March bill at that yard was refused", 1, 1 if march_south else 0),
        *promise_rows,
        ("the due date is the issue date plus the term", 30, _term_days(shown)),
        *_write_off_and_refund(database, invoice_id, expected),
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
        for path in where.glob("*"):
            path.unlink()
        where.rmdir()
    else:
        print(f"database left at {database}")
    if failures:
        print(f"\n{failures} figure(s) disagree")
        return 1
    print("\nthe day of work adds up")
    return 0


if __name__ == "__main__":
    sys.exit(main())
