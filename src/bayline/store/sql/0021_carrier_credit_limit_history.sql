-- The limit is a decision, and a decision with only its latest value is not a record: a site
-- that lowered an account's ceiling, then raised it again, cannot say from the carrier row
-- alone when either happened or what the figure was before. Each change keeps both numbers so
-- the history reads as the moves, not as a series of snapshots to diff.

CREATE TABLE carrier_credit_limit_changes (
    id TEXT PRIMARY KEY,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE CASCADE,
    previous_cents INTEGER NOT NULL CHECK (previous_cents >= 0),
    new_cents INTEGER NOT NULL CHECK (new_cents >= 0),
    changed_at TEXT NOT NULL
);

CREATE INDEX carrier_credit_limit_changes_carrier
    ON carrier_credit_limit_changes (carrier_id, changed_at);
