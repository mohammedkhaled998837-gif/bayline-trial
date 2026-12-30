-- The hours a facility accepts trucks, expressed in its own wall clock.
-- Weekdays follow ISO numbering: 1 is Monday, 7 is Sunday. A facility with no
-- rows here is treated as open around the clock, which is the behaviour every
-- site had before hours existed.

CREATE TABLE facility_hours (
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE CASCADE,
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 1 AND 7),
    opens_minute INTEGER NOT NULL CHECK (opens_minute >= 0 AND opens_minute < 1440),
    closes_minute INTEGER NOT NULL CHECK (closes_minute > opens_minute AND closes_minute <= 1440),
    PRIMARY KEY (facility_id, weekday)
);
