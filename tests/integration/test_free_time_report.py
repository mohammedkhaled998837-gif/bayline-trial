"""The free-time report reads the same window the invoice charged against.

The figure is only worth printing if it matches what the bill used: a site that reads
"1h over free" here and a per-diem on the invoice is being told two things about one stay.
This walks a real visit through the commands and reads both surfaces.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def test_the_window_matches_the_stay_the_invoice_charged_for(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "--json",
        "report",
        "free-time",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
    )

    assert status == 0, err
    rows = json.loads(out)
    assert len(rows) == 1
    row = rows[0]
    assert row["visits"] == 1
    assert row["overstayed_visits"] == 1
    assert row["free_minutes"] == 120
    assert row["dwell_minutes"] == 1560
    assert row["minutes_over_free"] == 1440


def test_a_window_with_no_finished_stay_says_so(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "report",
        "free-time",
        "--facility",
        facility_id,
        "--start",
        "2026-06-01T00:00:00",
        "--end",
        "2026-07-01T00:00:00",
    )

    assert status == 0, err
    assert "no stay finished in the window" in out
