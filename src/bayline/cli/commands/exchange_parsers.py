"""The parsers for the import and export commands.

One parser per kind of record, each carrying the flags that kind needs and the handler
that writes it. The handlers themselves live in ``exchange``; keeping the shape of the
command line in one module means a new export is a line here and a function there.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from bayline.cli.commands.exchange import (
    _export_aging,
    _export_appointments,
    _export_carriers,
    _export_collection,
    _export_contracts,
    _export_doors,
    _export_due,
    _export_free_time,
    _export_gate_events,
    _export_invoices,
    _export_promises,
    _export_receipts,
    _export_refunds,
    _export_shipments,
    _export_statement,
    _export_visits,
)
from bayline.cli.commands.exchange_imports import _import_handler
from bayline.services.exchange import (
    import_appointments,
    import_carriers,
    import_contracts,
    import_doors,
    import_shipments,
)
from bayline.services.exchange_imports_money import import_gate_events, import_receipts


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``export`` and ``import`` command groups."""

    export = subparsers.add_parser("export", help="write records to a CSV file")
    exports = export.add_subparsers(dest="export_command", metavar="KIND")

    _export_kinds(exports)

    imports = subparsers.add_parser("import", help="load records from a CSV file")
    kinds = imports.add_subparsers(dest="import_command", metavar="KIND")

    for name, importer, summary in (
        ("carriers", import_carriers, "carriers from CSV"),
        ("contracts", import_contracts, "detention contracts from CSV"),
        ("doors", import_doors, "doors from CSV"),
        ("shipments", import_shipments, "shipments from CSV"),
        ("appointments", import_appointments, "appointments from CSV"),
        ("gate-events", import_gate_events, "gate events from CSV"),
        ("receipts", import_receipts, "money that arrived from CSV"),
    ):
        parser = kinds.add_parser(name, help=summary)
        parser.add_argument("--file", required=True, dest="source", type=Path)
        if name in ("doors", "gate-events", "receipts"):
            parser.add_argument(
                "--facility",
                default=None,
                dest="facility_id",
                help="load the doors into this site instead of the one named in the file",
            )
        parser.set_defaults(handler=_import_handler(importer))


def _export_kinds(exports: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The kinds ``export`` knows how to write, one parser each."""

    _windowed_exports(exports)

    carriers = exports.add_parser("carriers", help="every carrier")
    _add_target(carriers)
    carriers.set_defaults(handler=_export_carriers)

    free_time = exports.add_parser(
        "free-time", help="the free window each carrier's finished stays used"
    )
    _add_target(free_time)
    free_time.add_argument("--facility", required=True, dest="facility_id")
    free_time.add_argument("--start", required=True)
    free_time.add_argument("--end", required=True)
    free_time.add_argument("--carrier", default=None, dest="carrier_id")
    free_time.set_defaults(handler=_export_free_time)

    promises = exports.add_parser(
        "promises", help="the days carriers said they would pay on, in a window"
    )
    _add_target(promises)
    promises.add_argument("--facility", required=True, dest="facility_id")
    promises.add_argument("--start", required=True)
    promises.add_argument("--end", required=True)
    promises.add_argument("--carrier", default=None, dest="carrier_id")
    promises.set_defaults(handler=_export_promises)

    collection = exports.add_parser(
        "collection", help="the invoices paid in a window, with the days each took"
    )
    _add_target(collection)
    collection.add_argument("--facility", required=True, dest="facility_id")
    collection.add_argument("--start", required=True)
    collection.add_argument("--end", required=True)
    collection.add_argument("--carrier", default=None, dest="carrier_id")
    collection.set_defaults(handler=_export_collection)

    _account_exports(exports)


def _account_exports(exports: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The exports that read one account or one money question: statement and the rest."""

    statement = exports.add_parser("statement", help="one carrier's account as rows")
    _add_target(statement)
    statement.add_argument("--carrier", required=True, dest="carrier_id")
    statement.add_argument("--start", required=True)
    statement.add_argument("--end", required=True)
    statement.set_defaults(handler=_export_statement)

    receipts = exports.add_parser("receipts", help="money that arrived in a window")
    _add_target(receipts)
    receipts.add_argument("--facility", required=True, dest="facility_id")
    receipts.add_argument("--start", required=True)
    receipts.add_argument("--end", required=True)
    receipts.add_argument("--carrier", default=None, dest="carrier_id")
    receipts.set_defaults(handler=_export_receipts)

    aging = exports.add_parser("aging", help="outstanding invoices by age band")
    _add_target(aging)
    aging.add_argument("--facility", required=True, dest="facility_id")
    aging.add_argument("--as-of", required=True, dest="as_of")
    aging.add_argument("--carrier", default=None, dest="carrier_id")
    aging.add_argument(
        "--by-carrier", action="store_true", dest="by_carrier", help="one block per carrier"
    )
    aging.set_defaults(handler=_export_aging)

    due = exports.add_parser("due", help="invoices falling due in the next days")
    _add_target(due)
    due.add_argument("--facility", required=True, dest="facility_id")
    due.add_argument("--as-of", required=True, dest="as_of")
    due.add_argument("--carrier", default=None, dest="carrier_id")
    due.add_argument("--within", default="14", help="how many days ahead to look")
    due.set_defaults(handler=_export_due)

    refunds = exports.add_parser("refunds", help="money sent back in a window")
    _add_target(refunds)
    refunds.add_argument("--facility", required=True, dest="facility_id")
    refunds.add_argument("--start", required=True)
    refunds.add_argument("--end", required=True)
    refunds.add_argument("--carrier", default=None, dest="carrier_id")
    refunds.set_defaults(handler=_export_refunds)


def _windowed_exports(exports: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The exports that take a window: the records that pile up day by day."""

    appointments = exports.add_parser("appointments", help="appointments in a window")
    _add_target(appointments)
    appointments.add_argument("--facility", required=True, dest="facility_id")
    appointments.add_argument("--start", required=True)
    appointments.add_argument("--end", required=True)
    appointments.set_defaults(handler=_export_appointments)

    visits = exports.add_parser("visits", help="trailer visits in a window")
    _add_target(visits)
    visits.add_argument("--facility", required=True, dest="facility_id")
    visits.add_argument("--start", required=True)
    visits.add_argument("--end", required=True)
    visits.set_defaults(handler=_export_visits)

    contracts = exports.add_parser("contracts", help="a facility's rate cards")
    _add_target(contracts)
    contracts.add_argument("--facility", required=True, dest="facility_id")
    contracts.add_argument("--carrier", default=None, dest="carrier_id")
    contracts.set_defaults(handler=_export_contracts)

    doors = exports.add_parser("doors", help="a facility's doors")
    _add_target(doors)
    doors.add_argument("--facility", required=True, dest="facility_id")
    doors.set_defaults(handler=_export_doors)

    shipments = exports.add_parser("shipments", help="a facility's freight")
    _add_target(shipments)
    shipments.add_argument("--facility", required=True, dest="facility_id")
    shipments.set_defaults(handler=_export_shipments)

    events = exports.add_parser("gate-events", help="gate events in a window, one row per event")
    _add_target(events)
    events.add_argument("--facility", required=True, dest="facility_id")
    events.add_argument("--start", required=True)
    events.add_argument("--end", required=True)
    events.set_defaults(handler=_export_gate_events)

    invoices = exports.add_parser("invoices", help="invoices at a facility")
    _add_target(invoices)
    invoices.add_argument("--facility", required=True, dest="facility_id")
    invoices.set_defaults(handler=_export_invoices)


def _add_target(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--out", required=True, dest="target", type=Path)
    parser.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
