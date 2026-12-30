-- A credit note raised in error has to be taken back without pretending it was
-- never written: the number is in a series a carrier may already hold, and the
-- audit trail has to keep both facts. The row stays, the moment it was reversed
-- is written beside it, and every total stops counting it from that moment on.

ALTER TABLE credit_notes ADD COLUMN reversed_at TEXT;
