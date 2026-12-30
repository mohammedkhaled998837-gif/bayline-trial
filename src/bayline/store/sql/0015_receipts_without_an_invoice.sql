-- A cheque can arrive before the bill it pays exists: a carrier settles a month
-- early, or pays a deposit, and until now the money had to be pinned to some
-- invoice that it was not really against. Money on account is a receipt with no
-- invoice, and a refund of that money names no invoice either.
--
-- SQLite cannot drop a NOT NULL in place, so the three money tables are rebuilt.
-- The rows are copied into temporary tables first: dropping a parent table with
-- children still in it would cascade the children away.

CREATE TEMP TABLE payments_copy AS SELECT * FROM payments;
CREATE TEMP TABLE refunds_copy AS SELECT * FROM refunds;
CREATE TEMP TABLE payment_allocations_copy AS SELECT * FROM payment_allocations;

DROP TABLE payment_allocations;
DROP TABLE refunds;
DROP TABLE payments;

CREATE TABLE payments (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE CASCADE,
    invoice_id TEXT REFERENCES invoices (id) ON DELETE CASCADE,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE CASCADE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    reference TEXT,
    received_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

INSERT INTO payments (id, facility_id, invoice_id, carrier_id, amount_cents, reference, received_at, created_at)
SELECT id, facility_id, invoice_id, carrier_id, amount_cents, reference, received_at, created_at
FROM payments_copy;

CREATE INDEX payments_invoice ON payments (invoice_id);
CREATE INDEX payments_facility ON payments (facility_id, received_at);

CREATE TABLE refunds (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE CASCADE,
    invoice_id TEXT REFERENCES invoices (id) ON DELETE CASCADE,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE CASCADE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    reason TEXT NOT NULL,
    refunded_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    payment_id TEXT REFERENCES payments (id) ON DELETE CASCADE
);

INSERT INTO refunds (id, facility_id, invoice_id, carrier_id, amount_cents, reason, refunded_at, created_at, payment_id)
SELECT id, facility_id, invoice_id, carrier_id, amount_cents, reason, refunded_at, created_at, payment_id
FROM refunds_copy;

CREATE INDEX refunds_invoice ON refunds (invoice_id);
CREATE INDEX refunds_facility ON refunds (facility_id, refunded_at);

CREATE TABLE payment_allocations (
    id TEXT PRIMARY KEY,
    payment_id TEXT NOT NULL REFERENCES payments (id) ON DELETE CASCADE,
    invoice_id TEXT NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    created_at TEXT NOT NULL,
    UNIQUE (payment_id, invoice_id)
);

INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
SELECT id, payment_id, invoice_id, amount_cents, created_at
FROM payment_allocations_copy;

CREATE INDEX payment_allocations_by_invoice ON payment_allocations (invoice_id);

DROP TABLE payments_copy;
DROP TABLE refunds_copy;
DROP TABLE payment_allocations_copy;
