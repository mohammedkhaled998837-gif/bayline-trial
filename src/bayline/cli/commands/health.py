"""Health command: answer whether the site database is usable right now."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

from bayline.cli.commands.kit import Context, ExitStatus
from bayline.cli.render import dump
from bayline.services.health import check_site


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``health`` command."""

    health = subparsers.add_parser("health", help="check schema, integrity and writability")
    health.add_argument(
        "--books",
        action="store_true",
        help="also report what money check finds, without changing the verdict",
    )
    health.set_defaults(handler=_health)


def _health(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    report = check_site(
        context.database,
        path=Path(args.db or ""),
        moment=datetime.now(tz=timezone.utc).replace(microsecond=0),
        books=args.books,
    )
    if context.as_json:
        out.write(dump(report.to_payload()) + "\n")
    else:
        for check in report.checks:
            state = "ok" if check.healthy else "FAILED"
            out.write(f"{check.name}: {state} ({check.detail})\n")
        for advisory in report.advisories:
            out.write(f"{advisory.name}: {advisory.detail}\n")
    return int(ExitStatus.OK) if report.healthy else int(ExitStatus.UNUSABLE)
