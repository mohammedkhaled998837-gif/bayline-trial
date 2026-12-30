"""Operating hours: parsing, coverage and the booking rule they enforce."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from tests.support import make_facility

from bayline.domain.hours import (
    DailyWindow,
    covering_window,
    covers,
    parse_clock,
    parse_window,
)
from bayline.errors import ConflictError, ValidationError
from bayline.services.hours import operating_hours, require_open, set_operating_hours
from bayline.store import repositories
from bayline.store.db import Database

CAIRO = "Africa/Cairo"
MONDAY_0600 = datetime(2026, 3, 2, 4, 0, tzinfo=timezone.utc)  # 06:00 Cairo


def test_parse_clock_reads_a_time_of_day() -> None:
    assert parse_clock("06:30") == 390
    assert parse_clock("00:00") == 0
    assert parse_clock("24:00") == 1440


@pytest.mark.parametrize("text", ["6:30", "06:3", "aa:bb", "25:00", "06:60", ""])
def test_parse_clock_refuses_malformed_times(text: str) -> None:
    with pytest.raises(ValidationError):
        parse_clock(text)


def test_parse_window_accepts_a_name_or_a_number() -> None:
    assert parse_window("Monday=06:00-14:00") == DailyWindow(1, 360, 840)
    assert parse_window("2=06:00-14:00") == DailyWindow(2, 360, 840)


def test_parse_window_refuses_an_unknown_day() -> None:
    with pytest.raises(ValidationError):
        parse_window("Funday=06:00-14:00")


def test_a_window_must_close_after_it_opens() -> None:
    with pytest.raises(ValidationError):
        DailyWindow(weekday=1, opens_minute=600, closes_minute=600)


def test_covers_requires_the_same_local_day() -> None:
    window = DailyWindow(1, 360, 840)

    assert covers(window, MONDAY_0600, MONDAY_0600 + timedelta(hours=8), CAIRO)
    assert not covers(window, MONDAY_0600, MONDAY_0600 + timedelta(hours=9), CAIRO)
    assert not covers(
        window, MONDAY_0600 - timedelta(hours=1), MONDAY_0600 + timedelta(hours=1), CAIRO
    )


def test_covers_rejects_another_weekday() -> None:
    window = DailyWindow(2, 360, 840)

    assert not covers(window, MONDAY_0600, MONDAY_0600 + timedelta(hours=1), CAIRO)


def test_a_window_ending_at_midnight_reaches_the_end_of_the_day() -> None:
    window = DailyWindow(1, 0, 1440)
    midnight = datetime(2026, 3, 2, 22, 0, tzinfo=timezone.utc)  # 00:00 Tuesday Cairo

    assert covering_window((window,), midnight, midnight + timedelta(minutes=1), CAIRO) is None


def test_setting_hours_replaces_the_previous_week(database: Database, moment: datetime) -> None:
    facility = make_facility(database, moment)

    set_operating_hours(
        database,
        facility.id,
        windows=(DailyWindow(1, 360, 840),),
        actor="amira",
        moment=moment,
    )
    set_operating_hours(
        database,
        facility.id,
        windows=(DailyWindow(1, 300, 900), DailyWindow(2, 300, 900)),
        actor="amira",
        moment=moment,
    )

    hours = operating_hours(database, facility.id)
    assert [(window.weekday, window.opens_minute) for window in hours] == [(1, 300), (2, 300)]
    entries = repositories.audit.list_for_entity(database, "facility", facility.id)
    assert entries[-1].action == "facility.hours"


def test_two_windows_on_one_weekday_are_refused(database: Database, moment: datetime) -> None:
    facility = make_facility(database, moment)

    with pytest.raises(ValidationError) as raised:
        set_operating_hours(
            database,
            facility.id,
            windows=(DailyWindow(1, 360, 780), DailyWindow(1, 720, 900)),
            actor="amira",
            moment=moment,
        )

    assert "overlap" in raised.value.details[0].reason


def test_a_facility_without_hours_is_always_open(database: Database, moment: datetime) -> None:
    facility = make_facility(database, moment)

    require_open(database, facility.id, start=moment, end=moment + timedelta(days=3))


def test_require_open_refuses_a_window_outside_the_hours(
    database: Database, moment: datetime
) -> None:
    facility = make_facility(database, moment)
    set_operating_hours(
        database,
        facility.id,
        windows=(DailyWindow(1, 360, 840),),
        actor="amira",
        moment=moment,
    )

    require_open(database, facility.id, start=MONDAY_0600, end=MONDAY_0600 + timedelta(hours=2))
    with pytest.raises(ConflictError) as raised:
        require_open(
            database, facility.id, start=MONDAY_0600, end=MONDAY_0600 + timedelta(hours=10)
        )

    assert "outside those hours" in raised.value.message
