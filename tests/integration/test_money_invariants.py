"""One bill through every money command, asking the books after each step.

The money rules are tested one at a time in the files that own them. This is the other
question: after a sequence an operator would actually run - a credit, a receipt, a promise, a
write-off, an unapplied receipt, a refund, a reversal - does the site still agree with itself?
After every step the check is the same three readings:

* the money check finds nothing,
* the carrier statement closes at what the invoice owes,
* the aging report and the portfolio name the same money.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import aging_total, billable_site, cli, statement_for
from tests.support import payload

AS_OF = "2027-06-01T00:00:00"


def _owed(site: Path, invoice_id: str) -> int:
    shown = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    return int(shown["outstanding_cents"])  # type: ignore[index]


def _books_agree(site: Path, facility_id: str, carrier_id: str, invoice_id: str) -> None:
    """The three readings every money surface has to agree on."""

    found = payload(cli(site, "--json", "money", "check")[1])
    assert found["problems"] == 0, found

    statement = payload(statement_for(site, carrier_id, as_json=True)[1])
    assert statement["closing_balance_cents"] == _owed(site, invoice_id)  # type: ignore[index]

    portfolio = payload(cli(site, "--json", "report", "portfolio", "--as-of", AS_OF)[1])
    assert aging_total(site, facility_id) == int(portfolio[0]["outstanding_cents"])  # type: ignore[index]


class Books:
    """One site's money, with the three readings asked after every step."""

    def __init__(self, site: Path) -> None:
        self.site = site
        self.facility_id, self.carrier_id, self.invoice_id = billable_site(site)

    def agrees(self, *, owed: int) -> None:
        """Assert the balance this step left, then that every surface says the same."""

        assert _owed(self.site, self.invoice_id) == owed
        _books_agree(self.site, self.facility_id, self.carrier_id, self.invoice_id)

    def run(self, *args: str) -> dict[str, object]:
        """Run one command that answers in JSON, and hand back what it said."""

        status, out, err = cli(self.site, "--json", *args)
        assert status == 0, err
        return payload(out)  # type: ignore[return-value]


def test_one_bill_through_every_money_command_keeps_the_books_agreeing(site: Path) -> None:
    books = Books(site)
    books.agrees(owed=5000)

    books.run("credit", "add", "--invoice", books.invoice_id, "--amount", "10.00", "--reason", "x")
    books.agrees(owed=4000)

    receipt = books.run(
        "payment",
        "receive",
        "--invoice",
        books.invoice_id,
        "--amount",
        "15.00",
        "--reference",
        "T1",
    )
    receipt_id = str(receipt["id"])
    books.run(
        "payment",
        "allocate",
        "--id",
        receipt_id,
        "--invoice",
        books.invoice_id,
        "--amount",
        "15.00",
    )
    books.agrees(owed=2500)

    promise = books.run(
        "invoice", "promise", "--id", books.invoice_id, "--amount", "25.00", "--for", "2030-01-15"
    )
    books.agrees(owed=2500)

    write_off = books.run(
        "invoice",
        "write-off",
        "--id",
        books.invoice_id,
        "--amount",
        "10.00",
        "--reason",
        "carrier dissolved",
    )
    books.agrees(owed=1500)

    books.run(
        "payment",
        "unapply",
        "--id",
        receipt_id,
        "--invoice",
        books.invoice_id,
        "--amount",
        "5.00",
        "--reason",
        "overpaid",
    )
    books.agrees(owed=2000)

    books.run(
        "refund", "create", "--payment", receipt_id, "--amount", "5.00", "--reason", "overpaid"
    )
    books.agrees(owed=2000)

    books.run(
        "invoice",
        "write-off-reverse",
        "--id",
        str(write_off["id"]),
        "--reason",
        "carrier is alive",
    )
    books.agrees(owed=3000)

    books.run("invoice", "promise-keep", "--id", str(promise["id"]))
    books.agrees(owed=3000)

    books.run("invoice", "pay", "--id", books.invoice_id, "--amount", "30.00")
    books.agrees(owed=0)


def test_the_sequence_leaves_nothing_for_the_letter(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(site, "invoice", "pay", "--id", invoice_id)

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
    assert payload(out)["letters"] == []  # type: ignore[index]
