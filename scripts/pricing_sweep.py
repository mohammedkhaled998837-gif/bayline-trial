#!/usr/bin/env python3
"""Price every stay length under a contract and check the shape of the answer.

A price list has properties that no single quote shows: a longer stay never costs less than a
shorter one, the first chargeable hour costs something, and the cap is the cap. A mistake in
the increment arithmetic or in a tier's threshold usually breaks one of them, and the quote for
the one visit somebody checked still looks right.

    uv run python scripts/pricing_sweep.py
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEP = ["uv", "run", "--locked", "--directory", str(ROOT), "bayline"]
# The contract the sweep prices: an hour free, then 20.00 an hour, capped at 240.00 a day.
FREE = 60
PER_DIEM = "480.00"
INCREMENT = 60
CAP = "240.00"
TIER = "480:60.00"
HOURS = 96


def run(database: Path, *arguments: str) -> str:
    """Run one command and return its output, refusing anything but a clean exit."""

    completed = subprocess.run(
        [*STEP, "--db", str(database), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise SystemExit(
            f"bayline {' '.join(arguments)} failed: {completed.stderr.strip() or completed.stdout}"
        )
    return completed.stdout


def cents(output: str) -> int:
    """The total on a quote line, as cents."""

    for line in output.splitlines():
        if "total" in line.lower():
            amount = line.split("$")[-1].split()[0].replace(",", "")
            return round(float(amount) * 100)
    raise SystemExit(f"no total in the quote:\n{output}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="leave the database in place")
    arguments = parser.parse_args()
    where = Path(tempfile.mkdtemp(prefix="bayline-pricing-"))
    database = where / "site.db"
    run(database, "db", "init", "--path", str(database))
    facility = _identifier(
        run(
            database,
            "--json",
            "facility",
            "add",
            "--code",
            "NORTH",
            "--name",
            "North",
            "--timezone",
            "Africa/Cairo",
        )
    )
    carrier = _identifier(
        run(database, "--json", "carrier", "add", "--code", "ACME", "--name", "Acme Haulage")
    )
    contract = _identifier(
        run(
            database,
            "--json",
            "contract",
            "add",
            "--facility",
            facility,
            "--carrier",
            carrier,
            "--code",
            "STD",
            "--from",
            "2026-01-01T00:00:00",
            "--free-minutes",
            str(FREE),
            "--per-diem",
            PER_DIEM,
            "--increment-minutes",
            str(INCREMENT),
            "--max-per-diem",
            CAP,
            "--tier",
            TIER,
        )
    )
    quotes = {
        hours: cents(
            run(database, "contract", "quote", "--id", contract, "--dwell-minutes", str(hours * 60))
        )
        for hours in range(1, HOURS + 1)
    }
    rows = [
        (
            "a longer stay never costs less",
            all(quotes[hours] <= quotes[hours + 1] for hours in range(1, HOURS)),
        ),
        ("the first chargeable hour costs something", quotes[2] > 0),
        ("an hour inside the free window costs nothing", quotes[1] == 0),
        ("no quote passes the daily cap", max(quotes.values()) <= round(float(CAP) * 100)),
        ("the sweep reaches the cap", max(quotes.values()) == round(float(CAP) * 100)),
    ]
    failures = 0
    for label, ok in rows:
        failures += not ok
        print(f"{label:48} {'yes' if ok else 'NO'}")
    print(f"\n{len(quotes)} quotes, from {quotes[1] / 100:,.2f} to {quotes[HOURS] / 100:,.2f}")
    if arguments.keep:
        print(f"database left at {database}")
    if failures:
        print(f"{failures} price(s) do not hold their shape")
        return 1
    print("the price list holds its shape")
    return 0


def _identifier(output: str) -> str:
    """The identifier out of a command's JSON."""

    import json

    return str(json.loads(output)["id"])


if __name__ == "__main__":
    sys.exit(main())
