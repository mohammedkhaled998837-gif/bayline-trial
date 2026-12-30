"""Metrics command: one snapshot of what the site is carrying."""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands.kit import Context, ExitStatus, table
from bayline.cli.render import emit
from bayline.prometheus import exposition
from bayline.services.metrics import site_metrics


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``metrics`` command."""

    metrics = subparsers.add_parser("metrics", help="print a snapshot of site counts")
    metrics.add_argument(
        "--prometheus",
        action="store_true",
        help="write the Prometheus text exposition instead of a table",
    )
    metrics.set_defaults(handler=_metrics)


def _metrics(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    snapshot = site_metrics(context.database)
    if args.prometheus:
        out.write(exposition(snapshot))
        return int(ExitStatus.OK)
    return emit(
        out,
        as_json=context.as_json,
        data=snapshot.to_payload(),
        text=table(("METRIC", "VALUE"), snapshot.rows()) + "\n",
    )
