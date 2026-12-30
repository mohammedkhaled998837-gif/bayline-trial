-- A credit note is money taken off an invoice, and an invoice carries tax. The
-- note has to say how much of it is tax, or the carrier's own tax return cannot
-- net the credit against the invoice it reduced: net plus tax has to close on
-- both documents.

ALTER TABLE credit_notes ADD COLUMN tax_cents INTEGER NOT NULL DEFAULT 0;

-- Existing notes were written as gross amounts against their invoice, so their
-- tax part is the invoice's own ratio. A tax-free invoice leaves them as they
-- were, with the whole amount as net.
UPDATE credit_notes
SET tax_cents = CAST(
    ROUND(
        amount_cents
        * (SELECT invoices.tax_cents FROM invoices WHERE invoices.id = credit_notes.invoice_id)
        * 1.0
        / NULLIF(
            (SELECT invoices.total_cents FROM invoices WHERE invoices.id = credit_notes.invoice_id),
            0
        )
    ) AS INTEGER
)
WHERE EXISTS (
    SELECT 1 FROM invoices
    WHERE invoices.id = credit_notes.invoice_id AND invoices.total_cents > 0
);
