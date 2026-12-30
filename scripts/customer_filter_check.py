#!/usr/bin/env python3
"""Every report that filters by carrier answers the same way for a code and an id, and refuses
a code that is not there.

A filter that quietly drops itself when the value does not match returns the whole site's
money under one carrier's name, and nobody sees it: the total is plausible and the report is
wrong. This builds two carriers, gives each a bill, and asks each filtered report three times:
by code, by id, and by a code that does not exist.

    uv run python scripts/customer_filter_check.py
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEP = ["uv", "run", "--locked", "--directory", str(ROOT), "bayline"]
WINDOW = ("--start", "2026-01-01T00:00:00", "--end", "2027-01-01T00:00:00")
# The reports that take a carrier filter, with the arguments they need besides it.
REPORTS: list[tuple[str, list[str]]] = [
    ("report credit-limits", []),
    ("report promises", []),
    ("report collection", list(WINDOW)),
    ("report billing", list(WINDOW)),
]


def run(database: Path, *arguments: str) -> tuple[int, str]:
    """Run one command and return its status with its output."""

    completed = subprocess.run(
        [*STEP, "--json", "--db", str(database), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )
    return completed.returncode, completed.stdout + completed.stderr


def seed(database: Path) -> tuple[str, str]:
    """Two carriers, each with one issued bill, and the identifiers of both."""

    run(database, "db", "init", "--path", str(database))
    facility = json.loads(
        run(
            database,
            "facility",
            "add",
            "--code",
            "NORTH",
            "--name",
            "North",
            "--timezone",
            "Africa/Cairo",
        )[1]
    )["id"]
    made = []
    for code in ("ACME", "BOLT"):
        carrier = json.loads(
            run(database, "carrier", "add", "--code", code, "--name", f"{code} Haulage")[1]
        )["id"]
        made.append((code, carrier))
    return facility, made  # type: ignore[return-value]


def bill(database: Path, facility: str, carrier: str, code: str, amount: str) -> None:
    """One issued bill for one carrier, written straight into the tables."""

    import sqlite3

    connection = sqlite3.connect(database)
    stamp = "2026-03-02T10:00:00+00:00"
    with connection:
        connection.execute(
            "INSERT INTO invoices (id, facility_id, carrier_id, number, period_start, period_end, "
            "status, issued_at, due_at, subtotal_cents, tax_cents, total_cents, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, 'issued', ?, ?, ?, 0, ?, ?, ?)",
            (
                f"inv-{code}",
                facility,
                carrier,
                f"BILL-{code}",
                "2026-03-01T00:00:00+00:00",
                "2026-04-01T00:00:00+00:00",
                stamp,
                "2026-04-01T00:00:00+00:00",
                int(amount),
                int(amount),
                stamp,
                stamp,
            ),
        )
    connection.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="leave the database in place")
    arguments = parser.parse_args()
    where = Path(tempfile.mkdtemp(prefix="bayline-filters-"))
    database = where / "site.db"
    run(database, "db", "init", "--path", str(database))
    facility = json.loads(
        run(
            database,
            "facility",
            "add",
            "--code",
            "NORTH",
            "--name",
            "North",
            "--timezone",
            "Africa/Cairo",
        )[1]
    )["id"]
    carriers = {}
    for code, amount in (("ACME", 20000), ("BOLT", 7000)):
        carriers[code] = json.loads(
            run(database, "carrier", "add", "--code", code, "--name", f"{code} Haulage")[1]
        )["id"]
        bill(database, facility, carriers[code], code, amount)

    failures = 0
    for command, extra in REPORTS:
        name = command.removeprefix("report ")
        by_code = run(database, *command.split(), "--carrier", "ACME", *extra)
        by_id = run(database, *command.split(), "--carrier", carriers["ACME"], *extra)
        wrong = run(database, *command.split(), "--carrier", "NOPE", *extra)
        rows = [
            (f"{name}: by code and by id agree", by_code[1].strip() == by_id[1].strip()),
            (f"{name}: a code that is not there is refused", wrong[0] != 0),
        ]
        if name == "credit-limits":
            # The filter has to bite: two accounts without it, one with it.
            everything = run(database, *command.split(), *extra)
            rows.append(
                (
                    f"{name}: the filter narrows the answer",
                    len(json.loads(by_code[1])) == 1 and len(json.loads(everything[1])) == 2,
                )
            )
        for label, ok in rows:
            failures += not ok
            print(f"{label:52} {'yes' if ok else 'NO'}")
    if not arguments.keep:
        shutil.rmtree(where, ignore_errors=True)
    else:
        print(f"database left at {database}")
    if failures:
        print(f"\n{failures} filter(s) answer wrongly")
        return 1
    print("\nevery carrier filter answers the same for a code and an id, and refuses a wrong one")
    return 0


if __name__ == "__main__":
    sys.exit(main())
