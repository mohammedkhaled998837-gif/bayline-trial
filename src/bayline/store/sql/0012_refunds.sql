-- Money going back out to a carrier. A credit note reduces what was billed; a
-- refund returns money that was actually received, so it is its own row with its
-- own date and its own reason rather than a negative receipt: a receipt is a
-- fact about a bank statement, and a refund is a different fact.

CREATE TABLE refunds (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE CASCADE,
    invoice_id TEXT NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE CASCADE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    reason TEXT NOT NULL,
    refunded_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX refunds_invoice ON refunds (invoice_id);
CREATE INDEX refunds_facility ON refunds (facility_id, refunded_at);
