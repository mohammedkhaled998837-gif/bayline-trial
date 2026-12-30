-- A carrier that comes every Tuesday at nine should be one row, not fifty.
-- A template names the door, the kind, the local weekday and the local start
-- minute; materialising a week turns each active template into real
-- appointments through the ordinary booking path, so every rule still applies.

CREATE TABLE appointment_templates (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE CASCADE,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE CASCADE,
    door_id TEXT REFERENCES doors (id) ON DELETE SET NULL,
    kind TEXT NOT NULL CHECK (kind IN ('drop', 'live', 'pickup')),
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 1 AND 7),
    start_minute INTEGER NOT NULL CHECK (start_minute >= 0 AND start_minute < 1440),
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes >= 15 AND duration_minutes <= 480),
    status TEXT NOT NULL CHECK (status IN ('active', 'retired')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX appointment_templates_facility ON appointment_templates (facility_id, weekday);
