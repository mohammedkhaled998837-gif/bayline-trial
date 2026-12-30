-- A site can open more than once a day: a morning shift and an evening shift,
-- with the gate closed in between. The weekday-only primary key is replaced by
-- (facility_id, weekday, position) so each window keeps its own row and order.

CREATE TABLE facility_opening_windows (
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE CASCADE,
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 1 AND 7),
    position INTEGER NOT NULL CHECK (position >= 1),
    opens_minute INTEGER NOT NULL CHECK (opens_minute >= 0 AND opens_minute < 1440),
    closes_minute INTEGER NOT NULL CHECK (closes_minute > opens_minute AND closes_minute <= 1440),
    PRIMARY KEY (facility_id, weekday, position)
);

INSERT INTO facility_opening_windows (facility_id, weekday, position, opens_minute, closes_minute)
SELECT facility_id, weekday, 1, opens_minute, closes_minute FROM facility_hours;

DROP TABLE facility_hours;
