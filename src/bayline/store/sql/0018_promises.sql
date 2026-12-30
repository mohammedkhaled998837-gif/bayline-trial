-- A carrier that says it will pay on a day is a fact the site works from: the collector
-- leaves the account alone until then, and the promise either holds or it does not.
-- Without a row the promise lives in somebody's memory, the account is chased the day
-- after it was given, and nobody can say afterwards whether the carrier kept its word.
-- So the amount, the day it was promised for, the note that came with it and how it
-- ended are stored against the invoice.

CREATE TABLE promises (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE CASCADE,
    invoice_id TEXT NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE CASCADE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    promised_for TEXT NOT NULL,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL,
    kept_at TEXT,
    broken_at TEXT,
    broken_reason TEXT
);

CREATE INDEX promises_invoice ON promises (invoice_id);
CREATE INDEX promises_facility ON promises (facility_id, promised_for);
