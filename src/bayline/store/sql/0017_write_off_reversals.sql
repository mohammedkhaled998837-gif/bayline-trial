-- A debt written off can come back: the carrier pays after all, or the site finds
-- the invoice was not dead and wants it chased again. The row stays, because the
-- decision was taken and the books keep both facts, and the moment it was reversed
-- is written beside it; every total stops counting it from that moment on.

ALTER TABLE write_offs ADD COLUMN reversed_at TEXT;
