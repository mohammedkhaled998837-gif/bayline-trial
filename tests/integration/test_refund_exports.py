"""The refund exports: the money sent back from one receipt, as a file.

`refund list` prints the rows; the export writes the same rows for a carrier's ledger, so these
tests pin the file against the screen it came from.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def test_the_refunds_against_an_invoice_export_as_csv(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "60.00"
    )
    assert status == 0, err
    receipt_id = json.loads(out)["id"]
    status, _, err = cli(
        site,
        "refund",
        "create",
        "--payment",
        receipt_id,
        "--amount",
        "10.00",
        "--reason",
        "overpaid",
    )
    assert status == 0, err
    rows = tmp_path / "refunds.csv"

    status, out, err = cli(site, "refund", "list", "--payment", receipt_id, "--export", str(rows))

    assert status == 0, err
    lines = rows.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "refunded_at,amount_cents,reason,invoice_id,payment_id"
    assert len(lines) == 2
    assert ",1000,overpaid," in lines[1]
    assert lines[1].endswith(receipt_id)
    assert "wrote the refunds" in out
