# The money rules, and the one place each lives

Every number a carrier sees comes from one function. This page is the map: the
rule, where it is written, and the test that holds it. If a rule needs to change,
it changes there and every screen follows.

## What is still owed

`domain.invoicing.outstanding_cents` — the invoice total less the credit notes and
the receipts applied to it, never below zero. `services.billing.outstanding_for`
loads the two sums and calls it; `services.billing.outstanding_cents` is the same
answer by invoice id. The invoice page, the portfolio, the aging report, the
reminder letters, the carrier page, the statement and the exported counter all
read through those, which is why they cannot disagree.
Tests: `tests/unit/test_invoicing.py`, `tests/unit/test_payments.py`
(`test_the_money_invariant_holds_on_every_surface`), and
`tests/unit/test_money_invariants_random.py`.

## When an invoice is finished

`services.billing.settle_if_covered` — an issued invoice with nothing owed on it
becomes paid, at the moment whichever of the two paths emptied it: an allocation
or a credit note. Nothing else decides that an invoice is done.
Tests: `tests/unit/test_credits.py`, `tests/unit/test_payments.py`.

## What one receipt has left on it

`domain.payments.unallocated_cents` — the receipt's amount less what its
allocations have applied. `payment show`, `payment allocate`, `payment unapplied`
and `report cash` all report the same remainder.
Tests: `tests/unit/test_payments.py`.

## A void

`services.invoicing.void_invoice` refuses an invoice that carries an allocation or
a live dispute; the statement reverses the charge and the credits that went with
it, the digest drops the invoice from the week, the aging report and the portfolio
never listed it, and the reminder letters stop.
Tests: `tests/integration/test_money_story.py`.

A receipt that only names an invoice does not block a void either: nothing was
charged with it, so the void moves it back to money on account. Only money applied
to the invoice blocks one.

A credit note does not block a void, and that is deliberate: a void says the
invoice was never owed, so a credit against it has nothing left to reduce, and the
statement reverses both in the same breath. A receipt does block it, because money
that arrived cannot be un-arrived by a status change. The two rules sit beside each
other in `void_invoice` so the difference is visible where it is decided.

A credit note counts receipts as well as earlier credits when it asks how much is
left to reduce, so a fully paid invoice has nothing left to credit: a credit there
would take the books past the invoice total, which is the state `money check`
reports as over-settled.

Money that has to go back to the carrier does not go through a credit note. A refund
sends back money a receipt is still holding, so the path is `payment unapply` first -
the receipt keeps the money it arrived with and the invoice owes it again - and then
`refund create --payment`. `payment unapply` refuses a receipt on a bill that was
taken back, and `refund create` refuses more than the receipt still holds that reached
no invoice, so neither can send back money the site never received.

The sequence a month runs through - a credit, a receipt, a promise, a write-off, an
unapplied receipt, a refund, a reversal and the last payment - is walked in
`tests/integration/test_money_invariants.py`, which asks the money check, the carrier
statement, the aging report and the portfolio the same question after every step.

## Credit limits

A site that keeps billing a carrier which never pays is making a credit decision, so the
decision is recorded: `carrier set-limit` stores what the site is willing to have outstanding
for that account, and `invoice issue` refuses a bill that would pass it. The figure is measured
against what the carrier owes everywhere, not one site's share, because the limit is one
decision about one account. Zero means no limit was set, which is how every carrier starts, so
a site that never names one is never held. The rule is `domain.carriers.over_the_limit`, and the
refusal names the balance, the limit and the bill.

## Tax on part of an invoice

`domain.credits.tax_share_cents` for a gross amount (a credit note) and
`domain.credits.tax_left_cents` for the tax still carried by what remains (a
dispute). Both round to the cent and both meet at the ends: a full credit takes
the whole tax back, an untouched invoice keeps it. Both ask
`domain.credits._proportional`, so the half-up rounding is written once even
though the two questions are asked from opposite ends.
Tests: `tests/unit/test_credits.py`.

## Tax on the whole invoice

`domain.invoicing.totals` asks `money.percent_of` for the tax on a draft, so a
rate in basis points is applied by one function in the product rather than by an
expression in each place that needs it. `money.percent_of` rounds half-up and
refuses a negative rate; `totals` refuses a negative subtotal before it asks.
Tests: `tests/unit/test_invoicing.py`, `tests/unit/test_money.py`.

## What a receipt still holds, and what an amount may be

`domain.payments.unallocated_cents` is the one answer to "how much of this
receipt is not applied yet". `domain.payments.positive_cents` is the one answer
to "is this an amount of money above zero", asked by recording a receipt,
applying one, and drafting either. Both refusals the second one makes are
pinned: zero, negative, a float and a bool are all refused.
Tests: `tests/unit/test_payments.py`.

## Money applied to the wrong invoice

`domain.payments.draft_unallocation` names the two refusals: a void invoice
cannot give money up, and no more can come off than was put on.
`repositories.payment_allocations.unapply` subtracts from the one row the receipt
and the invoice share and deletes it when nothing is left, and
`services.payments.unapply_payment` reopens an invoice the money had closed,
exactly as a refund does. The receipt keeps the money - it is still in the bank,
it is just no longer charged to that invoice - so `payment unapplied` reports it
and the statement does not count it.
Tests: `tests/unit/test_payments.py`, `tests/integration/test_money_story.py`.

## One invoice's trail

`invoice history --id` answers the question a carrier actually asks about one
invoice. `domain.invoice_history` orders the issue, each credit and its reversal,
each receipt at what was applied to this invoice, each refund and a void, and runs
the balance after every line, so the last line is what the invoice page shows.
The statement cannot answer it because a receipt can settle several invoices at
once; `services.invoice_history.history_for_invoice` is what loads it.
With `--out` the same trail is written as a page a carrier can be sent
(`domain.documents.render_history`), with the balance after every movement and
what is still owed at the foot.
Tests: `tests/unit/test_refunds.py`, `tests/integration/test_money_story.py`.

## What the statement counts

The statement counts a receipt at what was applied to invoices, not at the whole
cheque: it answers what the account owes, and money that has arrived and is not
against any invoice is money on account, reported by `payment unapplied`. Before
this release it counted the whole cheque, so a receipt holding money made the
statement disagree with the invoice page and the aging report.
Tests: `tests/integration/test_money_story.py`.

## Taking a credit note back

`services.credits.reverse_credit_note` writes `reversed_at` on the note and keeps
the row: the number is in a series the carrier may already hold, so the document
is not erased. `repositories.credit_notes.credited_total_cents` stops counting a
reversed note from that moment, while the same question asked about an earlier
moment still counts it for the period it was live. An invoice the credit had
closed goes back to `issued`, the same way a refund reopens one, and the
statement prints the credit and its reversal as two lines that net out.
Tests: `tests/unit/test_credits.py`, `tests/unit/test_statements.py`,
`tests/integration/test_money_story.py`.

## A refund

A credit note changes what was billed; a refund returns money that arrived. The
ceiling is `domain.refunds.refundable_cents`: never more than the receipts, and
never the same money twice, because what was already refunded comes off first.
`domain.refunds.balance_after_refund` takes the refunded money off the receipts
before asking `outstanding_cents`, so a refunded invoice owes it again, and
`services.refunds.create_refund` moves a paid invoice back to `issued` when the
refund leaves money owing - the aging report, the portfolio and the reminder
letter all count issued invoices, so a refunded invoice that stayed `paid` was
owed money no report could see. A refund keeps the day the invoice went out, so
it still ages from there.
`report facility-reconciliation --by-week --out` writes that grouping as a page.

`report facility-reconciliation --by-week` groups the same rows into weeks on the
site's clock, because a site's week is the one its staff work.

`report late` offers what a late-payment charge would be at an annual rate, using
`domain.finance.charge_for_days` and the outstanding figure every other screen reads.
It writes no ledger row: a finance charge is a policy, not a fact.

`report aging --out` writes the buckets as a page for the collection call.

Each aging band also says how much of its money a carrier promised to pay on a day that has
not passed. The promised figure sits inside the outstanding one, not beside it: the money is
still owed, and the column answers "how much of this is being waited on rather than chased".
The per-carrier roll-up and the CSV export carry the same column from the same rows, so the
screen, the sheet and the file cannot disagree about what a carrier said it would pay.

`report refunds --out` writes the period as a page, with each refund and its reason
under the totals.

`report reconciliation --out` writes the same period as a page, so the month-end file
and the table cannot disagree.

A refund carries the day the money went back, by the same rule and with the same
refusal of a future date: `domain.refunds.sent_back_on`.

A receipt carries the day the money arrived, not the day it was typed in:
`domain.payments.arrival` is the one place that rule lives, and it refuses a future
date because money cannot arrive before it arrives.

`payment history --export` writes that walk as CSV, row for row with the page.

`payment history` walks one receipt with the remainder after each step, so a carrier
disputing a single cheque is answered without the whole account.

`export statement` writes the same lines to CSV, so the sheet a carrier imports and
the page it was sent cannot disagree.

`invoice issue --apply-held` puts the carrier's held money against the new bill
through `services.payments.settle_invoice`, so the oldest cheque goes first there too.

`invoice show` lists the invoice's own refunds under the balance, each with the day
and the reason, so the page answers what went back and when.

The statement shows a refund as its own line between the credit and the payment
of the same moment; `report cash` shows it as a movement whose `kind` is
`refund`; An invoice is issued on a payment term in days (`invoice issue --term`), defaulting
to thirty; the term is the one place a due date comes from, and `domain.invoicing.term_days`
refuses a negative one.

`report held` lists every receipt still holding money with its age, oldest first: a
cheque nobody applied is the office's mistake, and the age is what makes it a queue.

`report drift` prints the same comparison for a person: every carrier, what its
statement closes at, what its invoices owe, and the difference.

The statement and the invoice pages are compared by `money check` over all time:
`statement_drift` names a carrier whose statement closes on a different number from
what its invoices owe, because the carrier reads the statement first.

An allocation is refused across sites as well as across carriers: the receipt's
facility and the invoice's facility must match, and `money check` names
`allocation_across_facilities` when a stored row breaks that.

`money check` names `refund_over_received` for money sent back that
never arrived.
## Money on account going back

A cheque is written for a round figure, so a receipt can hold money no invoice
ever used. Sending that money back is a refund too, but it is not a refund of an
invoice: nothing was charged, so nothing reopens. `refund create --payment` names
the receipt, and the row carries `payment_id` so every rule can tell the two apart.
The ceiling is `domain.refunds.refundable_from_receipt`: the receipt, less what it
was applied by, less what already went back. `domain.payments.unallocated_cents`
takes the refunded money off the remainder, so money that left cannot be allocated
to an invoice afterwards, and `payment show` reports what is held and lists what went back, and
`payment unapplied` lists the receipts that still hold money. The invoice's own balance ignores these refunds
(`repositories.refunds.refunded_total_cents` counts only rows without a
`payment_id`), and so does the statement: a refund of money on account never
reduced the bill, so it cannot raise it. `report cash` and `report refunds` do
count it, because money did leave the bank, and `report refunds` reports the part
that came out of money on account apart from the part that came off an invoice.

`statement` prints each receipt that names no invoice as a memo, dated, and reports
what is held for the carrier beside the balance, never inside
it: `services.statements.held_for` sums the same remainder rule over every receipt
the carrier wrote, and the balance keeps answering what the carrier owes.

Tests: `tests/unit/test_refunds.py`, `tests/unit/test_payments.py`,
`tests/integration/test_refund_on_account.py`.

Tests: `tests/unit/test_refunds.py`, `tests/unit/test_statements.py`,
`tests/integration/test_money_story.py`.

## A question about a past date

`domain.invoicing.issued_by` says when an invoice went out, or that it had not
gone out by the moment a report is about. The aging report, the portfolio and
the reminder letter all ask it, and all three pass their own as-of moment to
`services.billing.outstanding_for`, which counts only the credits raised and the
receipts that arrived by then. Two of the four drifted into answering with
today's figure; `tests/unit/test_money_as_of.py` holds the aging report, the
portfolio, the letter and the statement to one answer at three dates: before the
invoice existed, before the money arrived, and after it.

## The statement, week by week

`domain.statements.statement_weeks` reads the statement's own lines and cuts them at the
week boundary in the site's clock. Every figure on a week - billed, credited, paid,
refunded, net - is a sum over lines the statement already prints, and each week carries the
balance it opened on and the balance it left. The last week therefore ends on the
statement's closing balance; a second calculation would be a second answer.
Tests: `tests/unit/test_statements.py`, `tests/integration/test_weekly_and_aging.py`.

## The day a credit note was agreed

`credit add --raised-at` and `credit reverse --reversed-at` write the note's own date, and
`domain.credits.raised_within` is the one rule for whether that date sits in a window, both
ends inclusive. A note agreed on the fifth and typed on the twentieth moves the invoice's
balance on the fifth, which is the day the carrier was told; the list follows the same date,
so asking for March returns it.
Tests: `tests/integration/test_weekly_and_aging.py`.

## Which invoice a receipt refund names

A refund of money on account names the receipt and no invoice. The receipt may have
arrived against a bill, but nothing was applied to it, so naming that bill would show a
refund on an invoice whose balance never moved and would move the amount out of the
on-account column of `report refunds`. The refund's own date is the day the operator gives
it, not the day it was recorded: the money left when it left, and the weekly reports place
it there.
Tests: `tests/integration/test_refund_on_account.py`.

## A refund booked under the wrong account

`refund create --payment` copies the carrier and the facility from the receipt, so the
refund's header and its receipt always agree when a command writes the row.
`services.integrity._refunds_from_another_account` reports the row where they do not: a
backfill that filled the header by hand sends one account's money back under another
account's name, and the statement of the account that never received the cheque shows a
refund it cannot explain.
Tests: `tests/integration/test_money_check.py`.

## Money sent back with nothing behind it

A refund either reopens an invoice or returns part of a receipt. `refund create` asks for
one of the two, so `services.integrity._refunds_without_a_source` looks for the row a
backfill leaves: neither column set, money out of the site with no bill to credit and no
receipt to reduce. The check reports it rather than guessing which of the two it meant.
Tests: `tests/integration/test_money_check.py`.

## Whether a bill can be taken back

`domain.invoicing.void_blocked` is the one rule: money applied to an invoice stops a void,
because un-spending it is a refund rather than a correction. The command asks it before it
writes, and `invoice void --dry-run` asks the same function for its `blocked` flag, so a
preview cannot promise a void that the command would then refuse. A receipt that only
names the bill does not block it: the void moves that money to on account, and the preview
counts those receipts so the operator sees the move before it happens.
Tests: `tests/integration/test_money_surfaces.py`.

## A credit note written after the bill was taken back

`services.integrity._credits_after_void` reads the last `invoice.void` audit entry per
invoice and reports every credit note dated later than it. A credit note on a voided
invoice is ordinary - the void takes the notes with it - so the check is about the
order, not the pairing. Nothing a command writes can land after the void, which is what
makes the row a data fault rather than a business case.
Tests: `tests/integration/test_money_check.py`.

## Which bills fall due inside a window

`domain.invoicing.due_within` answers whether one invoice's due date sits inside a
window, both ends inclusive. `services.invoicing.list_invoices` applies it only when a
bound was given: a draft has no due date, and a list asked for no window has to keep
showing it. The day an operator types becomes the last instant of that day in the CLI,
so "due by Friday" includes a bill due on Friday.
Tests: `tests/unit/test_invoicing.py`, `tests/integration/test_money_story.py`.

## What a spread would do, before it does it

`services.payments._spread_inputs` reads the receipt's remainder and the carrier's open
invoices for both `spread_preview` and `spread_payment`, and both walk
`domain.payments.spread_plan`. A preview that built its own list could show an
allocation the write then refuses; reading the same inputs means the only way the two
disagree is a change made between the two commands, which the write reports as an
error rather than as a different answer.
Tests: `tests/integration/test_payment_allocation.py`.

## What one payment settled, as the carrier reads it

`domain.remittance.remittance` builds the advice from the stored allocations, not
from the invoices' totals, so a payment that settled part of a bill shows the part
it paid. It refuses an advice whose applied figure plus the money left over is not
the receipt: the page a carrier files has to add up to the cheque it came with.
What each invoice still owes is `services.billing.outstanding_for`, the same figure
the invoice page prints.
Tests: `tests/unit/test_remittance.py`, `tests/integration/test_receipt_story.py`.

## What is due next, against what is overdue

`report due` and `report late` are the same invoices read in opposite directions,
and both take their amount from `services.billing.outstanding_for`, so the sheet
the office calls from and the overdue list cannot quote different numbers for one
invoice. `domain.reports_money.due_calendar` owns only the window: an invoice due
on the as-of day is in it, one that fell due the day before is not, and one whose
outstanding figure is zero drops off rather than showing as a zero row.
Tests: `tests/unit/test_reports.py`, `tests/integration/test_money_story.py`.

## Closing an invoice

`services.billing.settle_and_record` asks `settle_if_covered` whether the money
covers an invoice and writes the audit line saying whether it closed, so a
receipt, an allocation and a credit note cannot answer "did this close the
invoice" differently. `domain.invoicing.settled_cents` is the sum of credit
notes and receipts; `outstanding_cents` clamps at zero, so the books check
needs that sum to notice an invoice settled beyond its total.
Tests: `tests/unit/test_invoicing.py`, `tests/unit/test_integrity.py`.

## A rate shown in a report

`money.basis_points_of` and `money.whole_percent_of` answer "what share of the
whole is this part" for every rate the reports show, both asking
`money._share_of` so the half-up rule is written once. A whole of zero answers
zero rather than raising, because a window that never opened has no share.
Tests: `tests/unit/test_money.py`.

## Money that arrived but was never applied

Two counts of received money exist and they answer different questions.
`repositories.payments.paid_total_cents` counts what allocations charged to an
invoice, which is what a balance asks. `repositories.payments.received_total_cents`
counts the receipts whose own header names the invoice, applied or not, which is
what a void has to ask: a cheque recorded against an invoice is money sitting
there whether or not it has been spread over lines yet.
Tests: `tests/integration/test_money_story.py`, `tests/unit/test_integrity.py`.

## The books against themselves

`services.integrity.check_money` names rows no command would have written: money
applied twice, money on a closed invoice, an invoice marked paid that still owes,
an invoice covered but left open, an invoice settled beyond its total. `money check`
prints them and exits 2; `health --books` reports them as an advisory without
calling a working site unusable.

A credit note's tax is the invoice's own proportion, and `domain.credits.tax_share_cents`
is the only place that proportion is worked out: a note of 5.00 on a bill charged 14%
carries 0.61 of tax, so the note and the bill net to nothing. `money check` names
`write_off_after_void` names a write-off on an invoice that was taken back: there was
no receivable to give up on. `write_off_beyond_the_balance` names an invoice whose write-offs add up to more than it
owed: `invoice write-off` refuses that row, so a stored one is a backfill that skipped
the rule. `promise_after_void` names an open promise on a bill that was taken back, and
`promise_beyond_the_balance` names open promises that add up to more than the invoice still
owes: `invoice promise` refuses both rows, and a promise is what keeps an account out of the
collector's list until a day, so a promise the books cannot honour hides a debt instead of
holding it. `refund_before_the_receipt` names money sent back before it arrived, which both refund
paths now refuse by dating through `domain.refunds.sent_back_on`. `invoice_total_mismatch` names a bill whose stored total is not its charges plus its tax,
which every balance rule reads and no command writes. `credit_tax_mismatch` names a
stored note whose tax is not that share, which is the shape
a hand-written backfill leaves. `credits_beyond_invoice_total` names an invoice whose notes
add up to more than it was billed after the write-offs: `credit add` refuses the note that would take it below
zero, so a stored row like that is two offices crediting one bill, and the extra money has
nowhere to sit.
Tests: `tests/unit/test_integrity.py`.

## What a carrier promised

A promise to pay is the only row that records a debt without moving it: the invoice keeps its
total, its status and its balance, and what the site gains is a day it agreed to wait until.
`invoice promise` stores the amount, the promised day and the note the carrier gave; the
amount cannot pass what the invoice still owes after credits, receipts, refunds and
write-offs, and the day cannot be one that has already gone by, because a carrier that
promises yesterday is a carrier that has not paid.

What was written off is not there to be credited, received or voided: the site stopped
carrying that part of the debt, so `credit add`, `invoice pay`, a payment allocation and
`invoice void` all refuse an amount that would reach into it, and the money a carrier sends
for that part belongs on account instead. Each of those refusals reads the balance from
`domain.invoicing.outstanding_cents` with the write-offs counted, which is the same sum every
screen shows, so no command can put the statement below zero on a bill the site already gave
up on.

A bill can be waited on for one day at a time. `invoice promise` refuses a second open
promise on the same invoice, because two open promises give the collector two days to wait
for and no way to say which one the carrier meant; a promise that ended does not block the
next one, which is how a carrier who promised again after breaking the first is recorded.
`money check` names `promise_open_twice` for a stored pair, which is a backfill that skipped
that rule.

A promise is not taken on a bill the carrier is disputing: the carrier is saying the charge is
wrong, so its promise to pay that charge is not a day the site can wait on, and the dispute has
to be answered first. `money check` names `promise_kept_without_the_money` for a promise closed
as kept on a bill that has received nothing: the site would then believe a debt was paid on a
day it was not, and chase the account later than it should.

A promise ends once. `invoice promise-keep` says the money arrived on the day, and
`invoice promise-break` says the day passed without it and what the carrier did instead.
Marking a promise kept after it was broken would leave two endings on one row, so both
commands refuse it.

The reminder letter leaves out a bill a carrier promised to pay while the promised day is
still ahead: the site said it would wait, and a letter that goes out anyway says otherwise.
The bill returns to the letter the day after the promise, because the carrier did not keep
it, and a broken promise holds nothing back. When the letter does go out with a bill whose
promise passed, the line names the promised day beside the due date: a carrier who promised
and did not pay is a different call from one who never answered. The digest keeps counting that bill as overdue,
because its figure is the same money the aging report shows; what the carriers promised for
the week ahead is named on the page beside it, as neither late nor paid.

`report worklist --as-of` is the morning in one list: the promises whose day passed first,
then the disputes blocking a bill, then the bills that are simply late, with the money beside
each. A bill a promise still holds is not on it until the day passes, because the site agreed
to wait; the promise's own day puts it back.

`report promises` adds the promises of a period up per carrier by how they ended, and by the
month the money was promised for. It also says how late each carrier is on the promises it
keeps: the mean days between the promised day and the day the money was recorded, over the
kept ones only, so a promise kept on its day reads zero, one paid early reads negative, and a
carrier that has kept none has no figure at all. `--past-due` is the other reading: the promises whose day
has passed, that nobody has closed and whose bill still owes something, which is the list of
calls to make in the morning; `--export` writes that list as rows for the person making the
calls. A promise for the first of April counts in April however
early it was given: the promised day is already the site's own calendar day, so no clock
conversion is applied to it.

## The room under a credit limit

`credit_room(limit_cents, owed_cents)` is the only place that answers what a carrier could
still owe. No limit is `None`, not zero: an account with no ceiling can be billed anything,
and zero would read as the opposite. The figure is not clamped, so a carrier past its limit
has negative room and the surfaces say how far past it is. `report credit-limits`, the
`carrier show` page and the issue check all read this one rule.

## The moves a credit limit went through

The carrier row keeps one limit, which is all the issue check needs. The history keeps the
moves: `carrier limits --id` reads them newest first, each with the figure it replaced.
`LimitChange.direction` names the move, and it is the only place that can tell removing a
limit from lowering it to zero, because both leave `credit_limit_cents` at zero on the
carrier. A limit re-entered at the figure it already had is not a move and is not recorded;
the audit entry still notes the command ran.

## The balance at an earlier moment

`carrier_outstanding(database, carrier_id, as_of=...)` answers what an account owed at a
moment, not today: a bill issued after that moment is in no balance then, a void bill is in
none at any moment, and the receipts and credits that arrived by then are the ones counted.
`carrier show --as-of` and `report credit-limits --as-of` both read it, so the page and the
report cannot disagree about whether a carrier was over its ceiling at the month end. A
receipt sitting unapplied on account does not lower a bill: it is money the site holds, not
money that settled anything.

## The credit position on the reminder letter

The letter chases one site's money; the limit is a decision about the whole account. When a
limit is set, the letter prints what the account owes across every yard, the ceiling, and
either the room left or how far past the limit it is. An account with no limit prints nothing
there, because there is no ceiling to report against. The figure is read at the letter's own
moment, so a letter written about last month states the position as it stood then.

## The credit position on the statement

The statement is the whole account over a period, so the balance it closes on is the figure
the limit is measured against: when a limit is set, the page prints the ceiling and either the
room left or how far past it the account closes. `report credit-limits` reads the same rule,
so the document the carrier receives and the report the office works from cannot disagree.

## The accounts past their ceiling on the weekly page

A limit checked only when a bill is issued is discovered a week late. The weekly digest names
the accounts already past theirs, furthest past first, reading the same rows as
`report credit-limits --over-only` rather than working the ceiling out again. The page prints
nothing there when every account is inside its limit.

## Reading the ceiling decisions in a window

`report credit-moves --start --end` prints every move the site made on a carrier's ceiling in
that window, newest first, with the figure it replaced and a signed delta. It reads the same
rows `carrier limits` does, so the account page and the review cannot disagree about a
decision. The window is half open, like every other report: a move made at the moment the next
window opens belongs to that window.

## Reading a ceiling on the worklist and the account page

The worklist row for an account past its ceiling says the figure in money - how far past it is
and what the ceiling was - because the note is read on a phone by somebody about to make the
call. The account page prints when the ceiling it shows was decided and which way it moved,
read from the same history `carrier limits` prints: a limit with no date beside it reads as if
it had always been there.

## The ceiling and the moves behind it

`money check` reports `credit_limit_history_drift` when a carrier carries a limit that its
history does not account for: a row with a ceiling and no move recorded, or a row whose figure
is not the one its last move left. The limit and its move are written in one transaction, so a
finding here means something wrote the row without the history, and the site would be judging
the carrier against a figure nobody decided.

## What the account owed when the decision was taken

Both `carrier limits` and `report credit-moves` print the balance the account carried on the
day of each move, read through the same rule every other surface uses. A ceiling lowered on an
account that was already past it is a different decision from one lowered on an account with
room, and the figures alone cannot tell them apart: the row marks the first case as over.

## Pricing a draft against the ceiling

`invoice draft --dry-run` prices the period and says whether issuing the bill would pass the
account's limit, with the room that is left, before anything is written. It reads `credit_room`
like every other surface, so the preview cannot promise an issue the command would then refuse.

## The ceiling in force at a moment

`report credit-limits --as-of` judges the balance against the ceiling that was in force then,
read from the history: a move recorded after that moment decided nothing then. An account with
no move at all is one the history cannot speak for, and the reading keeps the figure it has
today rather than treating silence as no limit.

## One rule for the ceiling in force at a moment

`ceiling_in_force(database, carrier, as_of)` is the only place that answers which limit held at
a moment. The credit reading, the account page, the reminder letter and the statement all read
it: a ceiling lowered last week did not hold in March, so a page about March states March's
figure. An account the history cannot speak for keeps the figure it carries today rather than
having that silence read as no limit.

## The door's trailer limit

A door carries the longest trailer it takes. `appointment add --trailer-length-ft` names the
trailer's length and is refused when it is longer than the door: a trailer that cannot be
unloaded there should not be booked into it. The flag is optional, because a desk that does not
know the length yet is not blocked, and leaving it out means the limit was not checked.
