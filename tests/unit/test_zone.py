"""Which clock a command works in: the site's own, unless the operator chose one.

The zone is a property of the yard, so a forgotten environment variable no longer
silently moves a site's day. What is left is the one case a single answer cannot serve:
sites in more than one zone, where the operator has to say which clock they mean.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from tests.support import make_facility

from bayline.cli.zone import DEFAULT_ZONE, resolve, site_zone
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 30, 0, tzinfo=timezone.utc)


def test_the_site_answers_when_nothing_was_asked_for(database) -> None:
    make_facility(database, MOMENT, zone="Africa/Cairo")

    assert resolve(database, environ={}) == "Africa/Cairo"


def test_the_zone_the_operator_asked_for_wins(database) -> None:
    make_facility(database, MOMENT, zone="Africa/Cairo")

    assert resolve(database, requested="Europe/London", environ={}) == "Europe/London"


def test_the_environment_answers_when_the_command_did_not(database) -> None:
    make_facility(database, MOMENT, zone="Africa/Cairo")

    chosen = resolve(database, environ={"BAYLINE_TIMEZONE": "Europe/London"})

    assert chosen == "Europe/London"


def test_a_named_site_answers_for_itself(database) -> None:
    cairo = make_facility(database, MOMENT, zone="Africa/Cairo")
    make_facility(database, MOMENT, code="SOUTH", zone="Asia/Dubai")

    assert resolve(database, facility_id=cairo.id, environ={}) == "Africa/Cairo"


def test_sites_that_agree_answer_together(database) -> None:
    make_facility(database, MOMENT, zone="Africa/Cairo")
    make_facility(database, MOMENT, code="SOUTH", zone="Africa/Cairo")

    assert resolve(database, environ={}) == "Africa/Cairo"


def test_sites_in_two_zones_leave_the_choice_to_the_operator(database) -> None:
    make_facility(database, MOMENT, zone="Africa/Cairo")
    make_facility(database, MOMENT, code="SOUTH", zone="Asia/Dubai")

    assert resolve(database, environ={}) == DEFAULT_ZONE


def test_a_site_that_is_not_there_leaves_it_to_the_command(database) -> None:
    make_facility(database, MOMENT, zone="Africa/Cairo")

    assert resolve(database, facility_id="fac_does_not_exist", environ={}) == DEFAULT_ZONE


def test_a_file_that_was_never_migrated_does_not_decide_the_clock() -> None:
    with Database.in_memory() as empty:
        assert site_zone(empty) is None


@pytest.mark.parametrize("zone", ["Africa/Cairo", "Asia/Dubai", "UTC"])
def test_a_site_is_always_read_back_the_way_it_was_written(database, zone: str) -> None:
    facility = make_facility(database, MOMENT, zone=zone)

    assert site_zone(database, facility.id) == zone
