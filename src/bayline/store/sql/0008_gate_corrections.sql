-- A departure can be wrong. Recording the true one is an event of its own, so
-- the gate keeps every version of the story instead of overwriting the first.
--
-- SQLite cannot widen a CHECK constraint in place, so the table is rebuilt and
-- the rows are copied across inside the migration's transaction.

CREATE TABLE gate_events_new (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE RESTRICT,
    appointment_id TEXT REFERENCES appointments (id) ON DELETE RESTRICT,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE RESTRICT,
    trailer_number TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (
        kind IN ('arrival', 'yard_in', 'yard_out', 'departure', 'correction')
    ),
    occurred_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    actor TEXT NOT NULL CHECK (length(trim(actor)) > 0)
);

INSERT INTO gate_events_new (id, facility_id, appointment_id, carrier_id, trailer_number, kind, occurred_at, recorded_at, actor)
SELECT id, facility_id, appointment_id, carrier_id, trailer_number, kind, occurred_at, recorded_at, actor
FROM gate_events;

DROP TABLE gate_events;

ALTER TABLE gate_events_new RENAME TO gate_events;

CREATE INDEX gate_events_by_appointment ON gate_events (appointment_id, occurred_at);
CREATE INDEX gate_events_by_trailer ON gate_events (facility_id, trailer_number, occurred_at);
