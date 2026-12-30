#!/usr/bin/env python3
"""Fill a database past every report's row cap and check the totals still hold.

A report that reads the first 500 rows and prints their total is wrong in a way a small test
never shows: the number looks plausible and the rows past the cap are simply missing. This seeds
more rows than any cap in the code names, runs every report, and compares each total with the
same figure taken straight from SQL.

    uv run python scripts/scale_check.py            # seed, run, compare
    uv run python scripts/scale_check.py --keep     # leave the database for a look
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEP = ["uv", "run", "--locked", "--directory", str(ROOT), "bayline"]
# One row past every cap the reports name: 500 rows, 200 invoices, 100 promises.
ROWS = 501
STAMP = "2026-03-02T10:00:00+00:00"


def run(database: Path, *arguments: str) -> object:
    """Run one command and return its JSON."""

    completed = subprocess.run(
        [*STEP, "--json", "--db", str(database), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise SystemExit(
            f"bayline {' '.join(arguments)} failed: {completed.stderr.strip() or completed.stdout}"
        )
    text = completed.stdout.strip()
    return json.loads(text) if text.startswith(("{", "[")) else {"output": text}


def seed(database: Path) -> None:
    """Write the rows straight into the tables, past every cap the reports carry."""

    connection = sqlite3.connect(database)
    connection.execute("PRAGMA foreign_keys = ON")
    with connection:
        facilities = [f"fac-{index:03d}" for index in range(3)]
        carriers = [f"car-{index:03d}" for index in range(3)]
        for index, facility in enumerate(facilities):
            connection.execute(
                "INSERT INTO facilities (id, code, name, timezone, created_at, updated_at) "
                "VALUES (?, ?, ?, 'Africa/Cairo', ?, ?)",
                (facility, f"SITE{index}", f"Site {index}", STAMP, STAMP),
            )
        for index, carrier in enumerate(carriers):
            connection.execute(
                "INSERT INTO carriers (id, code, name, status, created_at, updated_at) "
                "VALUES (?, ?, ?, 'active', ?, ?)",
                (carrier, f"CAR{index}", f"Carrier {index}", STAMP, STAMP),
            )
        for number in range(ROWS):
            facility = facilities[number % len(facilities)]
            carrier = carriers[number % len(carriers)]
            invoice = f"inv-{number:04d}"
            total = 10000 + number
            status = "issued" if number % 7 else "void"
            connection.execute(
                "INSERT INTO invoices (id, facility_id, carrier_id, number, period_start, "
                "period_end, status, issued_at, due_at, subtotal_cents, tax_cents, total_cents, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)",
                (
                    invoice,
                    facility,
                    carrier,
                    f"BILL-{number:04d}",
                    "2026-03-01T00:00:00+00:00",
                    "2026-04-01T00:00:00+00:00",
                    status,
                    STAMP,
                    "2026-04-01T00:00:00+00:00",
                    total,
                    total,
                    STAMP,
                    STAMP,
                ),
            )
            connection.execute(
                "INSERT INTO invoice_lines (id, invoice_id, kind, description, "
                "quantity_minutes, unit_rate_cents, amount_cents, position) "
                "VALUES (?, ?, 'detention', 'detention', 60, ?, ?, 1)",
                (f"lin-{number:04d}", invoice, total, total),
            )
            if number % 3 == 0 and status == "issued":
                receipt = f"pay-{number:04d}"
                connection.execute(
                    "INSERT INTO payments (id, facility_id, invoice_id, carrier_id, "
                    "amount_cents, reference, received_at, created_at) "
                    "VALUES (?, ?, ?, ?, 1000, ?, ?, ?)",
                    (receipt, facility, invoice, carrier, f"TRX-{number}", STAMP, STAMP),
                )
                connection.execute(
                    "INSERT INTO payment_allocations (id, payment_id, invoice_id, "
                    "amount_cents, created_at) VALUES (?, ?, ?, 1000, ?)",
                    (f"all-{number:04d}", receipt, invoice, STAMP),
                )
            if number % 5 == 0 and status == "issued":
                connection.execute(
                    "INSERT INTO credit_notes (id, facility_id, invoice_id, carrier_id, number, "
                    "amount_cents, reason, created_at) "
                    "VALUES (?, ?, ?, ?, ?, 500, 'goodwill', ?)",
                    (f"cre-{number:04d}", facility, invoice, carrier, f"CN-{number}", STAMP),
                )
    connection.close()


def owed_by_sql(database: Path, *, where: str = "") -> int:
    """What the bills owe, straight from the tables: total less receipts and credits."""

    connection = sqlite3.connect(database)
    # The only thing interpolated is a fixed clause the callers below write, never input.
    query = f"""
        SELECT COALESCE(SUM(
            MAX(0, invoices.total_cents
                - COALESCE((SELECT SUM(amount_cents) FROM payment_allocations
                            WHERE invoice_id = invoices.id), 0)
                - COALESCE((SELECT SUM(amount_cents) FROM credit_notes
                            WHERE invoice_id = invoices.id), 0)
                - COALESCE((SELECT SUM(amount_cents) FROM write_offs
                            WHERE invoice_id = invoices.id AND reversed_at IS NULL), 0))
        ), 0)
        FROM invoices WHERE invoices.status = 'issued' {where}
        """  # noqa: S608 - the only interpolation is a fixed clause
    total = int(connection.execute(query).fetchone()[0])
    connection.close()
    return total


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="leave the database in place")
    arguments = parser.parse_args()
    where = Path(tempfile.mkdtemp(prefix="bayline-scale-"))
    database = where / "site.db"
    run(database, "db", "init", "--path", str(database))
    seed(database)

    portfolio = run(database, "report", "portfolio", "--as-of", "2026-06-01T00:00:00")
    digest = run(database, "report", "digest", "--as-of", "2026-06-01T00:00:00")
    limits = run(database, "report", "credit-limits")
    statement = run(
        database,
        "report",
        "statement",
        "--carrier",
        "car-000",
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        "2027-01-01T00:00:00",
    )
    rows = [
        (
            "report portfolio, every site",
            owed_by_sql(database),
            sum(int(site["outstanding_cents"]) for site in portfolio),
        ),
        (
            "report digest, outstanding",
            owed_by_sql(database),
            int(digest["outstanding_cents"]),
        ),
        (
            "report credit-limits, owed in total",
            owed_by_sql(database),
            sum(int(row["outstanding_cents"]) for row in limits),
        ),
        (
            "report statement for one carrier",
            owed_by_sql(database, where="AND carrier_id = 'car-000'"),
            int(statement["closing_balance_cents"]),
        ),
        (
            "money check, findings",
            0,
            int(run(database, "money", "check")["problems"]),
        ),
        (
            "report portfolio, one site",
            owed_by_sql(database, where="AND facility_id = 'fac-000'"),
            int(portfolio[0]["outstanding_cents"]),
        ),
    ]
    print(f"{'report':44} {'sql':>14} {'report':>14}  ok")
    failures = 0
    for label, expected, reported in rows:
        ok = expected == reported
        failures += not ok
        print(f"{label:44} {expected:>14,} {reported:>14,}  {'yes' if ok else 'NO'}")
    if not arguments.keep:
        shutil.rmtree(where, ignore_errors=True)
    else:
        print(f"database left at {database}")
    if failures:
        print(f"\n{failures} report(s) disagree with the tables")
        return 1
    print(f"\n{ROWS} bills, every report agrees with SQL")
    return 0


if __name__ == "__main__":
    sys.exit(main())
