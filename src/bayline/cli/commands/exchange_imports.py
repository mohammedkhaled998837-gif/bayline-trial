"""Reading a CSV back in: the file, the row report, and what to say when it is refused.

Every import command does the same three things around the importer it calls, so the three
sit together here and the export commands stay in `exchange.py`.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from bayline.cli.commands.kit import Context, ExitStatus, validation_failure
from bayline.cli.render import dump
from bayline.domain.exchange import ImportReport


def _import_handler(
    importer: Callable[..., ImportReport],
) -> Callable[[Context, argparse.Namespace, TextIO], int]:
    """One CLI handler for every import kind, so the four cannot drift apart."""

    def handler(context: Context, args: argparse.Namespace, out: TextIO) -> int:
        facility_id = getattr(args, "facility_id", None)
        if facility_id is None:
            report = importer(context.database, _read(args.source), actor=context.actor)
        else:
            report = importer(
                context.database, _read(args.source), actor=context.actor, facility_id=facility_id
            )
        return _report(report, as_json=context.as_json, out=out)

    return handler


def _read(path: Path) -> str:
    if not path.exists():
        raise validation_failure("file", f"{path} does not exist")
    # utf-8-sig, not utf-8: an Excel "CSV UTF-8" export starts with a BOM, and
    # reading it as plain utf-8 would hide the first header behind it.
    return path.read_text(encoding="utf-8-sig")


def _report(report: ImportReport, *, as_json: bool, out: TextIO) -> int:
    if as_json:
        out.write(dump(report.to_payload()) + "\n")
    else:
        out.write(f"{report.entity}: accepted {report.accepted}, rejected {report.rejected}\n")
        for error in report.errors:
            out.write(f"  row {error.row_number}: {error.message}\n")
    if report.is_failure:
        return int(ExitStatus.UNUSABLE)
    if report.is_partial:
        return int(ExitStatus.NEGATIVE)
    return int(ExitStatus.OK)
