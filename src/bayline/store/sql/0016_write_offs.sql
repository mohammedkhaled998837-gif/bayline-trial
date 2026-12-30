-- A receivable the site has given up on is not a credit and not a refund: the
-- carrier did not pay and nothing went back, the site simply stopped carrying the
-- debt. Without a row for it the invoice sits in the aging report for ever and the
-- balance never reaches zero, so the amount written off is stored against the
-- invoice, with the day it was written and the reason the books record.

CREATE TABLE write_offs (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE CASCADE,
    invoice_id TEXT NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE CASCADE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    reason TEXT NOT NULL,
    written_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX write_offs_invoice ON write_offs (invoice_id);
CREATE INDEX write_offs_facility ON write_offs (facility_id, written_at);
