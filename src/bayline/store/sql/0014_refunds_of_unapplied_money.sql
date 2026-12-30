-- A carrier can overpay, and money that arrived without an invoice to sit
-- against is money on account. Sending it back is a refund too, but it is not a
-- refund of an invoice: nothing was charged, so nothing reopens. The receipt it
-- came from is what the row names.

ALTER TABLE refunds ADD COLUMN payment_id TEXT REFERENCES payments (id) ON DELETE CASCADE;
