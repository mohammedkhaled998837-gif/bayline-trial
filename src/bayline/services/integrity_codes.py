"""The codes the money check can report, in the order the checks run."""

from __future__ import annotations

OVER_ALLOCATED_RECEIPT = "receipt_over_allocated"
ALLOCATION_ON_A_CLOSED_INVOICE = "allocation_on_a_closed_invoice"
RECEIPT_ON_A_CLOSED_INVOICE = "receipt_on_a_closed_invoice"
REFUND_OVER_RECEIVED = "refund_over_received"
INVOICE_OVER_SETTLED = "invoice_over_settled"
PAID_INVOICE_STILL_OWES = "paid_invoice_still_owes"
COVERED_INVOICE_STILL_OPEN = "covered_invoice_still_open"
REFUND_ON_A_CLOSED_INVOICE = "refund_on_a_closed_invoice"
ALLOCATION_ACROSS_CARRIERS = "allocation_across_carriers"
ALLOCATION_ACROSS_FACILITIES = "allocation_across_facilities"
RECEIPT_ON_ANOTHER_CARRIERS_INVOICE = "receipt_on_another_carriers_invoice"
REFUND_BEYOND_HELD = "refund_beyond_held"
STATEMENT_DRIFT = "statement_drift"
CREDIT_AFTER_VOID = "credit_after_void"
REFUND_WITHOUT_A_SOURCE = "refund_without_a_source"
REFUND_FROM_ANOTHER_ACCOUNT = "refund_from_another_account"
CREDIT_TAX_MISMATCH = "credit_tax_mismatch"
CREDITS_BEYOND_TOTAL = "credits_beyond_invoice_total"
INVOICE_TOTAL_MISMATCH = "invoice_total_mismatch"
REFUND_BEFORE_THE_RECEIPT = "refund_before_the_receipt"
WRITE_OFF_BEYOND_THE_BALANCE = "write_off_beyond_the_balance"
WRITE_OFF_AFTER_VOID = "write_off_after_void"
PROMISE_BEYOND_THE_BALANCE = "promise_beyond_the_balance"
PROMISE_AFTER_VOID = "promise_after_void"
PROMISE_OPEN_TWICE = "promise_open_twice"
PROMISE_KEPT_WITHOUT_THE_MONEY = "promise_kept_without_the_money"
CREDIT_LIMIT_HISTORY_DRIFT = "credit_limit_history_drift"

# Every code `money check` can report, in the order the checks run.

MONEY_CODES = (
    OVER_ALLOCATED_RECEIPT,
    ALLOCATION_ON_A_CLOSED_INVOICE,
    RECEIPT_ON_A_CLOSED_INVOICE,
    REFUND_OVER_RECEIVED,
    INVOICE_OVER_SETTLED,
    PAID_INVOICE_STILL_OWES,
    COVERED_INVOICE_STILL_OPEN,
    REFUND_ON_A_CLOSED_INVOICE,
    ALLOCATION_ACROSS_CARRIERS,
    ALLOCATION_ACROSS_FACILITIES,
    RECEIPT_ON_ANOTHER_CARRIERS_INVOICE,
    REFUND_BEYOND_HELD,
    STATEMENT_DRIFT,
    CREDIT_AFTER_VOID,
    REFUND_WITHOUT_A_SOURCE,
    REFUND_FROM_ANOTHER_ACCOUNT,
    CREDIT_TAX_MISMATCH,
    CREDITS_BEYOND_TOTAL,
    INVOICE_TOTAL_MISMATCH,
    REFUND_BEFORE_THE_RECEIPT,
    WRITE_OFF_BEYOND_THE_BALANCE,
    WRITE_OFF_AFTER_VOID,
    PROMISE_BEYOND_THE_BALANCE,
    PROMISE_AFTER_VOID,
    PROMISE_OPEN_TWICE,
    PROMISE_KEPT_WITHOUT_THE_MONEY,
    CREDIT_LIMIT_HISTORY_DRIFT,
)
