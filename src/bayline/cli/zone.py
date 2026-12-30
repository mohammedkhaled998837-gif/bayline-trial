"""Which wall clock a command reads its arguments in and prints its answer in.

The clock belongs to the site, not to the machine: a yard in Cairo reads nine in
the morning as nine in the morning whether or not the operator remembered to
export anything. ``--timezone`` and ``$BAYLINE_TIMEZONE`` still win, for the
rare command that reads one site's times against another clock, and a database
that holds sites in more than one zone needs one of them, because there is no
single wall clock to fall back on.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from bayline.errors import NotFoundError, StorageError
from bayline.store import repositories
from bayline.store.db import Database

ENV_VAR = "BAYLINE_TIMEZONE"
DEFAULT_ZONE = "UTC"


def resolve(
    database: Database,
    *,
    requested: str | None = None,
    facility_id: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> str:
    """The zone this command reads and prints in."""

    chosen = requested or (environ if environ is not None else os.environ).get(ENV_VAR)
    if chosen:
        return chosen
    return site_zone(database, facility_id) or DEFAULT_ZONE


def site_zone(database: Database, facility_id: str | None = None) -> str | None:
    """The site's own zone, when one site is in play.

    A named site answers for itself. Otherwise the database answers only when its
    sites agree, and nothing is returned for a database with no sites yet, sites in
    more than one zone, or a file that has not been migrated: the command that
    follows says what is wrong with it better than this lookup could.
    """

    try:
        if facility_id:
            return repositories.facilities.get(database, facility_id).timezone
        zones = {facility.timezone for facility in repositories.facilities.list_all(database)}
    except (StorageError, NotFoundError):
        return None
    return zones.pop() if len(zones) == 1 else None
