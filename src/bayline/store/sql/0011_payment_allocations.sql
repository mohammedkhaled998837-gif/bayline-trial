-- One cheque usually settles more than one invoice. A receipt is the money that
-- arrived; an allocation says which invoice it paid and how much of it. The
-- receipt keeps the invoice it was received against as its header, and the
-- allocations are what every balance is counted from.
--
-- The unique key is the rule that a receipt cannot be applied to the same
-- invoice twice: two rows would be one allocation written in two halves, and the
-- history would stop saying what was decided. Partial allocations are the normal
-- case, and a receipt may stay partly unallocated until the next invoice.

CREATE TABLE payment_allocations (
    id TEXT PRIMARY KEY,
    payment_id TEXT NOT NULL REFERENCES payments (id) ON DELETE CASCADE,
    invoice_id TEXT NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    created_at TEXT NOT NULL,
    UNIQUE (payment_id, invoice_id)
);

CREATE INDEX payment_allocations_by_invoice ON payment_allocations (invoice_id);

-- Every receipt written before this table existed paid its own invoice in full.
INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
SELECT 'pal_' || id, id, invoice_id, amount_cents, created_at FROM payments;
