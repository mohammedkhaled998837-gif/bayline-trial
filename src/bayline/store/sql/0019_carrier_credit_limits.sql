-- A carrier that keeps promising and never pays is a credit decision, and the site makes it
-- once and then forgets where it wrote it down. The limit is stored on the carrier so the
-- issue command can hold a new bill against it: zero means no limit was set, which is the
-- state every carrier starts in, so nothing changes until an operator names one.

ALTER TABLE carriers ADD COLUMN credit_limit_cents INTEGER NOT NULL DEFAULT 0;
