"""Audit commands: read who changed what."""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands.kit import Context, ExitStatus, moment, repositories, table
from bayline.cli.parsing import positive_int
from bayline.cli.render import dump
from bayline.domain.audit import AuditEntry


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``audit`` command group."""

    group = subparsers.add_parser("audit", help="read the append-only audit trail")
    actions = group.add_subparsers(dest="audit_command", metavar="ACTION")

    recent = actions.add_parser("recent", help="the most recent changes across the site")
    recent.add_argument("--limit", default=50, type=positive_int)
    recent.set_defaults(handler=_recent)

    entity = actions.add_parser("entity", help="every change recorded against one record")
    entity.add_argument("--type", required=True, dest="entity_type")
    entity.add_argument("--id", required=True, dest="entity_id")
    entity.set_defaults(handler=_entity)


def _recent(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    entries = repositories.audit.list_recent(context.database, args.limit)
    _render(entries, context, out)
    return int(ExitStatus.OK)


def _entity(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    entries = repositories.audit.list_for_entity(context.database, args.entity_type, args.entity_id)
    _render(entries, context, out)
    return int(ExitStatus.OK)


def _render(entries: list[AuditEntry], context: Context, out: TextIO) -> None:
    if context.as_json:
        out.write(dump([payload(entry) for entry in entries]) + "\n")
        return
    rows = [
        (
            moment(entry.occurred_at, context.zone),
            entry.actor,
            entry.action,
            f"{entry.entity_type}:{entry.entity_id}",
        )
        for entry in entries
    ]
    out.write(table(("WHEN", "ACTOR", "ACTION", "RECORD"), rows) + "\n")


def payload(entry: AuditEntry) -> dict[str, object]:
    """The JSON shape of an audit entry."""

    return {
        "sequence": entry.sequence,
        "occurred_at": entry.occurred_at.isoformat(),
        "actor": entry.actor,
        "action": entry.action,
        "entity_type": entry.entity_type,
        "entity_id": entry.entity_id,
        "detail": entry.detail,
    }
