"""Everything a command needs that is not its own arguments."""

from __future__ import annotations

from dataclasses import dataclass

from bayline.store.db import Database


@dataclass(slots=True)
class Context:
    """The open database, the operator, and how to render the answer.

    Commands that work on a file rather than a live site (verifying or restoring
    a backup) are given an empty in-memory database they never touch, so every
    handler keeps one signature.
    """

    database: Database
    actor: str
    zone: str
    as_json: bool
