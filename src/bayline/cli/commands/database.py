"""Database lifecycle commands: initialise, migrate and inspect."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TextIO

from bayline.cli.commands.kit import Context, ExitStatus
from bayline.cli.parsing import positive_int
from bayline.cli.render import dump, emit
from bayline.services.backup import (
    backup_site,
    prune_backups,
    restore_site_backup,
    verify_site_backup,
)
from bayline.store.migrations import applied_versions, apply_pending, load_migrations


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``db`` command group."""

    group = subparsers.add_parser("db", help="create or migrate the site database")
    actions = group.add_subparsers(dest="db_command", metavar="ACTION")

    init = actions.add_parser("init", help="create a new database and apply every migration")
    init.add_argument("--path", type=Path, required=True, help="where to create the database")
    init.set_defaults(handler=_init, create_database=True)

    migrate = actions.add_parser("migrate", help="apply pending migrations to the open database")
    migrate.set_defaults(handler=_migrate)

    status = actions.add_parser("status", help="show the schema version and pending migrations")
    status.set_defaults(handler=_status)

    backup = actions.add_parser("backup", help="write a consistent copy of the database")
    backup.add_argument("--to", required=True, dest="target", type=Path)
    backup.set_defaults(handler=_backup)

    prune = actions.add_parser("prune", help="delete the oldest backups, keeping the newest")
    prune.add_argument("--dir", required=True, dest="directory", type=Path)
    prune.add_argument("--match", required=True, help="the name prefix this series owns")
    prune.add_argument("--keep", required=True, type=positive_int, help="how many to keep")
    prune.add_argument(
        "--dry-run", action="store_true", help="list what would go without deleting it"
    )
    prune.set_defaults(handler=_prune, needs_database=False)

    verify = actions.add_parser("verify", help="check a backup file before trusting it")
    verify.add_argument("--file", required=True, dest="backup_file", type=Path)
    verify.set_defaults(handler=_verify, needs_database=False)

    restore = actions.add_parser("restore", help="restore a verified backup into a new file")
    restore.add_argument("--from", required=True, dest="backup_file", type=Path)
    restore.add_argument("--to", required=True, dest="target", type=Path)
    restore.set_defaults(handler=_restore, needs_database=False)


def _init(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    path: Path = args.path
    applied = apply_pending(context.database)
    return emit(
        out,
        as_json=context.as_json,
        data={"database": str(path), "applied": list(applied)},
        text=f"created {path} with schema version {applied[-1] if applied else 0}\n",
    )


def _migrate(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    applied = apply_pending(context.database)
    if context.as_json:
        out.write(dump({"applied": list(applied)}) + "\n")
    elif applied:
        out.write(f"applied migrations {', '.join(str(version) for version in applied)}\n")
    else:
        out.write("schema is already up to date\n")
    return int(ExitStatus.OK)


def _status(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    applied = applied_versions(context.database)
    available = [migration.version for migration in load_migrations()]
    pending = [version for version in available if version not in set(applied)]
    if context.as_json:
        out.write(dump({"applied": list(applied), "pending": pending}) + "\n")
    else:
        out.write(f"schema version {applied[-1] if applied else 0} of {len(available)}\n")
        out.write(f"pending migrations: {', '.join(str(v) for v in pending) or 'none'}\n")
    return int(ExitStatus.OK)


def _backup(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    source = Path(args.db)
    written = backup_site(context.database, source=source, target=args.target, actor=context.actor)
    return emit(
        out,
        as_json=context.as_json,
        data={"backup": str(written)},
        text=f"wrote backup {written}\n",
    )


def _prune(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    removed = prune_backups(args.directory, match=args.match, keep=args.keep, dry_run=args.dry_run)
    verb = "would remove" if args.dry_run else "removed"
    if context.as_json:
        out.write(
            dump(
                {
                    "removed": [str(path) for path in removed],
                    "kept": args.keep,
                    "dry_run": args.dry_run,
                }
            )
            + "\n"
        )
        return int(ExitStatus.OK)
    if not removed:
        out.write(f"nothing to prune: {args.keep} or fewer backups match {args.match}\n")
        return int(ExitStatus.OK)
    for path in removed:
        out.write(f"{verb} {path}\n")
    out.write(f"{verb} {len(removed)} backup(s), kept {args.keep}\n")
    return int(ExitStatus.OK)


def _verify(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    versions = verify_site_backup(args.backup_file)
    return emit(
        out,
        as_json=context.as_json,
        data={"backup": str(args.backup_file), "schema": list(versions)},
        text=f"{args.backup_file} is intact, schema {versions[-1] if versions else 0}\n",
    )


def _restore(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    written = restore_site_backup(backup=args.backup_file, target=args.target)
    return emit(
        out, as_json=context.as_json, data={"restored": str(written)}, text=f"restored {written}\n"
    )
