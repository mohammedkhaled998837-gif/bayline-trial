-- An invoice that has been paid only knew that it was paid. A statement has to
-- put the payment on a date, so the moment is kept next to the status.

ALTER TABLE invoices ADD COLUMN paid_at TEXT;
