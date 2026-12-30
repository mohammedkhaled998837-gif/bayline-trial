-- A dispute settled after the invoice was issued cannot be an edit of that
-- invoice: the carrier already holds it. It becomes a credit note, numbered in
-- its own series, capped by what is left of the invoice after earlier credits.

CREATE TABLE credit_notes (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE CASCADE,
    invoice_id TEXT NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE CASCADE,
    number TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (facility_id, number)
);

CREATE INDEX credit_notes_invoice ON credit_notes (invoice_id);
