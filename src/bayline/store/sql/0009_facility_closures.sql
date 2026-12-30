-- Weekly hours say when a site is normally open. A closure is the exception: a
-- public holiday, a stocktake, a day the yard cannot take trailers. One row per
-- site and day, so a booking on that day can be refused and the slot search
-- stops offering it.

CREATE TABLE facility_closures (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE RESTRICT,
    day TEXT NOT NULL CHECK (length(day) = 10),
    reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (facility_id, day)
);

CREATE INDEX facility_closures_by_day ON facility_closures (facility_id, day);
