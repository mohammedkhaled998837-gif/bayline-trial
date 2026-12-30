-- Carriers pay in instalments, and a payment is a fact with a date, an amount
-- and a reference from the bank statement. Keeping one row per receipt lets the
-- statement and the aging report show what has actually landed.

CREATE TABLE payments (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE CASCADE,
    invoice_id TEXT NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE CASCADE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    reference TEXT,
    received_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX payments_invoice ON payments (invoice_id);
CREATE INDEX payments_facility ON payments (facility_id, received_at);
