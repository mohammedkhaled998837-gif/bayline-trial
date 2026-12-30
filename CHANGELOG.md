# Changelog

All notable changes to Bayline are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
semantic versioning.

## [Unreleased]

## [0.9.11] - 2026-12-30

### Fixed

- Every command reads and prints wall-clock times on the site's own clock. A command that
  works on a site and was given no `--timezone` used to read its times on UTC, so a yard in
  Cairo had its day moved by two hours, and a stay that spans the April clock change was
  billed an hour long: 230.00 where the contract bands give 220.00. The zone now comes from
  the database, `--timezone` and `$BAYLINE_TIMEZONE` still win, and a database holding sites
  in more than one zone leaves the choice to the operator.
- A day argument is read as a calendar day rather than as an instant, so `invoice promise
  --for`, `report promises` and the promise export no longer name the day before.
- The day of work prices a stay over the April clock change from the contract's bands.

## [0.9.10] - 2026-12-30

### Added

- The day of work now walks a whole yard month, not one bill: two carriers appear in a single
  report and their site outstanding adds up to both bills, a disputed line stops an invoice and
  the credit it leaves is carried into the balance, and the month close prints its pages with
  the cover naming the same total the pages add up to.

## [0.9.9] - 2026-12-30

### Added

- The day of work works the detention charge out from the contract's bands, by hand, for two
  visits: one under the cap (7 increments of 480.00 = 3,360.00) and one that passes it (the
  same stay capped at 1,000.00). The script compares each figure with the bill the program
  raised, so the pricing is measured rather than read back off its own output.

### Added

- `scripts/pricing_sweep.py` prices every stay length from one hour to four days under one
  contract and checks the shape of the answer: a longer stay never costs less, an hour inside
  the free window costs nothing, and no quote passes the daily cap. It runs in CI.

## [0.9.8] - 2026-12-30

### Fixed

- `report credit-limits --carrier` accepts a carrier's code as well as its identifier, and
  refuses a name that matches nothing: it used to compare the value with identifiers only, so a
  code returned an empty report and a wrong name looked like an account that owed nothing.

### Added

- `scripts/customer_filter_check.py` asks every filtered report three times - by code, by id,
  and by a code that is not there - and runs in CI.

## [0.9.7] - 2026-12-30

### Added

- The day of work now measures a promise holding the overdue letter back until its day passes,
  a write-off taking the balance down and its reversal putting it back, a refund leaving that
  much owing again, and the due date being the issue date plus the term.

### Added

- `scripts/scale_check.py` fills a database past every cap the reports name - 501 bills across
  three sites and three carriers, with receipts and credits - then compares each report's total
  with the same figure taken straight from SQL. It runs in CI beside the day of work, so a
  report that reads the first page and prints its total fails the build.

## [0.9.6] - 2026-12-30

### Added

- The day-of-work script covers two yards and the month boundary: a trailer that arrived in
  March and left on the first of April belongs to the April bill, and the March run at that yard
  is refused for having nothing to bill. It also checks that each bill's own lines add up to its
  total.

### Fixed

- `appointment add --trailer-length-ft` is checked against the door's own limit: the limit was
  stored and shown and nothing read it, so a 60 ft trailer was accepted on a 48 ft door.
- A database file with no tables answers with `E_STORAGE` naming `bayline db init` instead of
  a traceback about a missing table.

### Fixed

- The printed invoice subtracts what each receipt applied to the bill, not the size of the
  cheque: an overpaid bill was showing the whole receipt, so the page subtracted more than the
  carrier ever owed and the balance due read zero. One line per allocation, and the lines add
  up to the balance.
- The statement's "received, not against an invoice" block shows the money a receipt still
  holds rather than the whole cheque: a receipt that paid a bill left only its difference
  unapplied.
- `invoice issue` on a bill already issued says which moves the bill has instead of printing
  "not issued" as if it were a state, and `invoice pay` over the balance names the amount in
  money and points at `payment receive` then `payment allocate`.
- A database file whose directory hands it loose permissions is put right rather than refused,
  so `db init` followed by a command works on any machine.

## [0.9.5] - 2026-12-30

### Fixed

- The program starts again on Python 3.11 and 3.12: a command group was registered twice in
  `report`, and argparse refuses the second registration there, so `bayline --help` died before
  any command ran. A test reads the command modules for a repeated registration, so the
  duplicate is caught on every version, and another starts the program for real.
- A database file is accepted on Windows: the permission check reads POSIX mode bits, which
  Windows reports from the read-only flag, so every file there looked readable by other users.
  The check is skipped when `os.name == "nt"`.

### Added

- `tzdata` for Windows only: `ZoneInfo` reads the system time zone database, which Windows does
  not ship, so every command that touched a facility's zone failed with "unknown time zone".

### Changed

- The account page, the reminder letter and the statement state the ceiling that was in force
  at the moment they answer about, read from the credit history through one rule, so a page
  about a past period no longer quotes today's limit.

### Fixed

- `report credit-limits --as-of` judges a past balance against the ceiling that was in force
  at that moment, not the one the account carries today: a limit lowered last week did not
  hold in March.

### Added

- `invoice draft --dry-run` says whether issuing the bill would pass the account's credit
  limit and how much room is left, so an operator hears it while the period is a preview
  rather than after pressing issue.

### Added

- `carrier limits` and `report credit-moves` print what the account owed on the day of each
  move, and mark the decisions taken on an account that was already past its new ceiling.

## [0.9.4] - 2026-12-30

### Added

- `money check` reports `credit_limit_history_drift`: a carrier carrying a limit its history
  does not account for, either with no move recorded or with a figure its last move did not
  leave. The limit and its move are written together, so a finding means a row was written
  without one.

### Changed

- The worklist row for an account past its ceiling says the figure in money ("$40.00 past its
  $10.00 limit") instead of a count of cents, because the note is read on a phone before a call.
- `carrier show` says when the ceiling it prints was decided and which way it moved.

### Added

- `report credit-moves --start --end` reads the ceiling decisions the site took in a window,
  newest first: what the figure was, what it became, and whether the move tightened the
  account. `--carrier` narrows it to one account and `--export` writes the rows.

### Added

- The weekly digest names the accounts already past their credit limit, furthest past first,
  so a ceiling is not discovered a week late by whoever happens to open the credit report.

### Added

- The statement page prints the account's credit position under the balance it closes on: the
  ceiling it was given and either the room left or how far past the limit it closes.

### Added

- The overdue letter states the account's credit position beside the bill it chases: what the
  carrier owes across every yard, the ceiling it was given, and either the room left or how
  far past the limit it already is. An account with no limit prints nothing there.

### Added

- `report credit-limits --as-of MOMENT` reads each ceiling against the balance the account
  carried at that moment, which is what a month-end review asks: a bill issued afterwards is
  in no balance then, and a void bill is in none at any moment.

### Fixed

- `carrier show --as-of` answers with the balance as it stood at the moment it was asked
  about; it used to report today's balance whatever moment it was given.
- The issue check reads `credit_room` like every other surface instead of repeating the
  comparison against the limit.

### Added

- `carrier limits --id` reads the moves a carrier's credit limit went through, newest first,
  each with the figure it replaced and whether it raised, lowered, set or removed the ceiling.
  A limit re-entered at the same figure is not recorded as a move.

### Fixed

- One rule for the room under a credit limit: the account page, the credit report and the
  issue check read `credit_room` instead of three copies, two of which clamped at zero. A
  carrier past its limit now reads the same on every surface, as negative room rather than
  full on one page and over on another.

## [0.9.3] - 2026-12-30

### Added

- `carrier show` answers a carrier's call on one page: the room left under its credit limit
  (or how far past the limit it already is, which is not the same as no limit set), and the
  days it said it would pay by. A promise kept or broken drops off the page as history.

### Changed

- The command modules import what they need from `bayline.cli.commands.kit` instead of
  reaching into five modules each, so the surface a command works against is in one place.

### Removed

- A stray `notes.csv` a credit export had left in the repository root; nothing read it.

## [0.9.2] - 2026-12-30

### Added

- `invoice issue --dry-run` says what a draft would be issued for, the day it would fall due
  on the term asked for, and whether the carrier's credit limit would stop it, without
  issuing anything.

### Fixed

- `invoice issue --term` accepts a number of days again; the flag was read as text, so every
  issue that named a term was refused as a term that was not a whole number.

## [0.9.1] - 2026-12-30

### Added

- `report credit-limits` reads the ceiling beside the balance: one row per account with the
  limit, what it owes across every yard it is billed at, the room left and whether it is past
  the limit. The accounts already past theirs come first, then the ones nearest their ceiling;
  `--over-only` names just those, and `--export` writes the rows.

## [0.9.0] - 2026-12-30

### Added

- `carrier set-limit` records what the site is willing to have outstanding for one carrier,
  across every yard it is billed at, and `invoice issue` refuses a bill that would pass it.
  Zero means no limit was set, which is how every carrier starts, so a site that has not made
  the credit decision sees no change. The rule is one function, and the refusal names the
  balance, the limit and the bill.
- One interaction test runs a full operator day: two carriers on capped contracts, a trailer
  that arrives at 23:30 and leaves at 00:10, the March bill with tax, a dispute settled with a
  credit, a receipt applied to the bill, the overdue letter and the month close. It then holds
  every money surface to the same balance, checks the site's clock decided the month, and asks
  whether anything is dangling.
- `docs/runbook.md` and `docs/architecture.md` describe the morning list, the promise and the
  credit limit, which is what an operator reads before a shift.

## [0.8.99] - 2026-12-30

### Added

- `report worklist --all-sites` ranks every site's calls in one list: the oldest broken promise
  anywhere comes first, not the oldest at the first site read. Each row carries its site in the
  table, the JSON and the export, because the same carrier can be late at two yards and the two
  calls are different ones.
- The weekly digest names how many calls the morning list holds for the day it is read on, from
  the same service the worklist report reads.

### Changed

- The worklist export carries a `site` column.

## [0.8.98] - 2026-12-30

### Added

- `report worklist --facility --as-of` is the morning in one list: the promises whose day
  passed first, then the disputes blocking a bill, then the bills that are simply late, with
  the money beside each and the rows on `--export`. Each of the three had a report of its own,
  and reading three reports to build one call list is how a promise gets missed.
- A bill a promise still holds is not on the worklist until the promise's day passes: the site
  agreed to wait for it, and the promise's own day puts it back.
- The late calls on the worklist are the bills the reminder letter names, which is the test
  that holds the two surfaces together.

## [0.8.97] - 2026-12-30

### Added

- One interaction test walks a single bill through a credit, a receipt, an allocation, a
  promise, a write-off, an unapplied receipt, a refund, a write-off reversal, a kept promise
  and the last payment, and asks the money check, the carrier statement, the aging report and
  the portfolio the same question after every step. The rules were tested one at a time; this
  is the test that they hold together.

### Changed

- `docs/money.md` said the product does not model money going back to a carrier. It does: a
  refund sends back what a receipt still holds, so the path is `payment unapply` and then
  `refund create`, and the page now names the two refusals that keep that path honest.

## [0.8.96] - 2026-12-30

### Fixed

- `invoice promise` refuses a bill the carrier is disputing: a carrier saying the charge is
  wrong is not promising to pay it, so the dispute has to be answered before the site takes a
  day to wait on. The promise goes through once the dispute is settled.
- `money check` names `promise_kept_without_the_money`: a promise closed as kept on a bill
  that has received nothing. The site would then believe a debt was paid on a day it was not,
  and chase the account later than it should.

## [0.8.95] - 2026-12-30

### Added

- The promise report says how late each carrier is on the promises it keeps: the mean days
  between the promised day and the day the money was recorded, over the kept ones only. A
  promise kept on its day reads zero, one paid early reads negative, and a carrier that has
  kept none has no figure - which answers whether the carrier's word is worth waiting on,
  where the counts alone only said how much was collected.
- `report promises --past-due --export PATH` writes the morning list as rows, with how many
  days past each promise is and what is still waited on.

## [0.8.94] - 2026-12-30

### Added

- The aging page names the promised money the table beside it already showed: each band's
  line carries its promised figure, and the foot says what the whole day holds that carriers
  named a day for.

### Fixed

- `money check` reads a promise against what the bill was billed, not the balance it has
  today. A credit, an early receipt or a write-off legitimately shrinks a promised bill, and
  the check was calling each of those a finding; a promise bigger than the bill it is about
  is still named.
- Taking a write-off back reopens the bill it settled on: written off 20.00, paid the 30.00
  left, then reversed, the bill stayed marked paid while owing 20.00, and no report could see
  that money.
- `report promises --past-due` leaves out a bill that was paid anyway: the carrier kept its
  word early, and there is nothing to call about.

## [0.8.93] - 2026-12-30

### Fixed

- A bill the site wrote part of off is closed to every other way of putting money back on it.
  Crediting it, paying it, allocating a receipt to it and voiding it each reached into the
  written-off part and left the carrier statement closing below zero with the money check
  naming two findings about one invoice. All four now count the write-offs when they ask what
  is left, and the money a carrier sends for that part belongs on account.
- `invoice void` refuses a bill that carries a live write-off or an open promise, and names
  the command that takes the decision back first; the dry run says what it found before
  anything moves.
- `money check` reads the credit ceiling as the total less the write-offs, so a note over the
  part the site already gave up on is named.

## [0.8.92] - 2026-12-30

### Added

- Each aging band says how much of its money a carrier promised to pay on a day that has not
  passed. The promised figure sits inside the outstanding one, because the money is still
  owed; what the column answers is how much of it the site is waiting on rather than chasing.
  The per-carrier roll-up and the aging export carry the same column from the same rows.

### Changed

- The aging export carries a `promised_cents` column, so a spreadsheet worked beside the
  screen reads the same bands.

### Fixed

- The money check no longer writes the balance arithmetic by hand: what a bill owed before
  write-offs is asked of the same sum the balance uses, with only the write-offs left out, so
  a check cannot name a row the product is happy with.

## [0.8.91] - 2026-12-30

### Added

- The overdue letter names the last day a carrier promised to pay, when that day is behind
  it: a carrier who promised and did not pay is a different call from one who never answered.
- The month close names what is promised for after the closed month on its cover and in its
  JSON: the money is neither billed nor received, but it is the first thing the next month
  waits for.
- `report promises --past-due --all-sites` gives a group one row per site for the promises
  whose day passed and nobody closed, added up from the same rows the per-carrier list reads.

### Fixed

- A bill is waited on for one day at a time: `invoice promise` refuses a second open promise
  on the same invoice, because two open promises give the collector two days to wait for and
  no way to say which one the carrier meant. A promise that ended does not block the next.
- `money check` names `promise_open_twice`: a stored pair of open promises on one bill, which
  is a backfill that skipped that rule.
- The weekly digest keeps a promised bill in its overdue figure, the same money the aging
  report shows, and names what the carriers promised for the week ahead beside it. Reading
  its late list from the letter's own service had made the two surfaces disagree the moment a
  promise existed.

## [0.8.90] - 2026-12-30

### Added

- The invoice page names the days a carrier said it would pay on, with what each was for
  and how it ended, in the table and in the JSON. The balance does not move for a promise,
  so without this line a call about a late bill has nothing to read.
- `report promises --past-due` lists the promises whose day has passed and that nobody has
  closed, soonest first, with how many days past and what is still waited on: the calls to
  make in the morning.
- `export promises` writes those rows as CSV for the window, so a collection team can work
  the list in a sheet.

### Fixed

- A reminder letter leaves out a bill the carrier promised to pay, while the promised day is
  still ahead: the site said it would wait, and a letter that goes out anyway says otherwise.
  The bill comes back into the letter the day after the promise, because the carrier did not
  keep it. A broken promise holds nothing back.
- `invoice remind --ignore-promises` chases the whole list anyway, for the call that needs it.

## [0.8.89] - 2026-12-30

### Added

- A promise to pay: `invoice promise` records the day a carrier said the money arrives,
  with the note it came with. Nothing moves - the invoice keeps its total and its balance -
  but the site now has a day it agreed to wait until, instead of a promise in somebody's
  memory. Only an issued bill can be promised against, the amount cannot pass what it still
  owes after credits, receipts, refunds and write-offs, and the day cannot be one that has
  already gone by.
- `invoice promise-keep` says the money arrived on the day, `invoice promise-break` says the
  day passed without it and what the carrier did instead, and `invoice promises` lists the
  days one bill was promised for. A promise ends once: a kept promise cannot be broken, and
  a broken one cannot be kept.
- `report promises` adds the promises of a period up per carrier by how they ended - kept,
  broken, still open - and what the kept ones were worth.
  `--by-month` cuts them by the month the money was promised for, `--all-sites` gives a
  group one row per site, and `--export` writes the rows behind the figures.

### Fixed

- `money check` names `promise_after_void`: an open promise on a bill that was taken back,
  where there is no debt to promise against.
- `money check` names `promise_beyond_the_balance`: open promises that add up to more than
  the invoice still owes, so the site is waiting on money it never billed.

## [0.8.88] - 2026-12-30

### Added

- `invoice write-off-reverse` puts a written-off debt back on the books when the carrier
  pays after all; the row keeps its amount and its reason and every total counts it
  The statement and the invoice's own trail show both the write-off and the reversal,
  so the closing balance comes back to what is owed.

## [0.8.87] - 2026-12-30

### Added

- The month close says what the month gave up on: the cover carries the written-off
  figure and the JSON names it, beside what was credited and received.
- The invoice's own money trail lists the write-off, so its last line can be reached from
  its first.

### Fixed

- The weekly digest counts what was written off: it comes off the week's net the way a
  credit does, and the page says the figure when there is one.
  A write-off the site took back is not counted, in the digest or on the close.

## [0.8.86] - 2026-12-30

### Added

- A write-off: the amount a site stopped carrying on an invoice that will never be
  paid, stored with the day it was written and the reason, and taken off the balance
  the way a credit is. Only a charged invoice can be written off, never above what it
  still owes. The carrier statement counts it as a movement, so the closing balance and
  the invoices still agree.
- `report write-offs` reads the money a site stopped carrying in a period, per carrier,
  with the rows behind it on `--export`.
  `--by-month` cuts the same money by the month the decision was taken in.
- `report write-offs --all-sites` gives a group one row per site and the total.
  A write-off the site took back is left out: the month did not lose that money after
  all.
- `money check` names `write_off_beyond_the_balance`: an invoice written off for more
  than it owed.
- `money check` names `write_off_after_void`: a write-off on a bill that was taken back,
  where there was no receivable to give up on.
- The invoice page shows what was written off beside what was credited and received.

## [0.8.85] - 2026-12-30

### Fixed

- The refusal that names the period a bill already covers reads in the site's clock, so
  an operator is told the day the site is on.
- The refusal that stops a contract being voided after it priced a bill names that bill's
  period in the site's clock too.
- The refusal that says a credit note was already reversed names the day it was reversed
  in the site's clock.

## [0.8.84] - 2026-12-30

### Added

- `report tax` now nets the tax a credit note gave back: it prints the tax charged,
  the tax credited and the figure to file, and a reversed note leaves the tax standing.
  The CSV it writes carries the same three figures.
- `report tax --by-month` cuts the same figure month by month, the way a return is filed.
  `--export` writes that cut as CSV, one row per month.
- `report tax --all-sites` files the group's return: each site's own figure in a row, and
  the total the return is filed from.
  `--export` writes those rows as CSV, with the total at the foot.
- `report tax --all-sites --by-month` gives the group a row per site and month, read in
  each site's own clock.

### Fixed

- The invoice list page prints its periods and its printed date in the site's clock,
  so a March period no longer reads as starting on the last of February.
- The disputes pages and the credits page print the day the site was on, so a page
  written after midnight no longer carries yesterday's date.

## [0.8.83] - 2026-12-30

### Fixed

- Every report and export page refuses to replace a file already at the path it was
  given, and every one of those commands takes `--force` to replace it on purpose.
- `invoice remind` refuses to replace a letter already in the folder: a letter that
  may have been sent is a record, and `--force` is what overwrites one.
- `report digest --out` refuses to replace the page already at that path, with `--force`
  to overwrite it.
- An overdue letter written after midnight is named for the site's day, so a run at half
  past eleven at night in Cairo no longer files itself under the day before.
- The CSV a report writes with `--export` follows the same rule as the export command:
  an existing file is refused unless `--force` is given.

## [0.8.82] - 2026-12-30

### Fixed

- Every `export` refuses to replace a file that is already at the path, and says which
  file it would have replaced: `--force` is what overwrites one.

## [0.8.81] - 2026-12-30

### Added

- `export free-time`: the free window each carrier's finished stays used, one row
  per carrier.
- `report free-time`: how much of each finished stay the contract's free window covered,
  per carrier, with the share of stays that ran past it, cut by the month each trailer
  arrived in, and the figures as CSV on `--export`.

### Fixed

- `money check` names `invoice_total_mismatch`: a bill whose stored total is not its
  charges plus its tax.
- `money check` names `refund_before_the_receipt`: money sent back before the receipt
  it returns arrived.
- A contract's start and end dates printed as the day before for any site east of UTC:
  the stored instant is UTC, and its own date is not the site's day.
- The same day rule now holds on the carrier page, which prints the same contract dates.
- An invoice's due date reads in the site's clock on the one-line summary, so a bill due
  just after midnight is not reported as due the day before.
- Invoice periods read in the site's clock on the invoice list and on the stale-draft
  report, so a March period no longer starts on the last of February.

## [0.8.80] - 2026-12-30

### Fixed

- A refund of money on account could be dated in the future while a refund against
  an invoice could not; both are dated by the same rule now.

### Added

- `export collection`: the invoices paid in a window, one row each, with the days
  between the invoice going out and the money arriving.
- `report collection`: how many days each carrier took to pay, per carrier and as the
  site's own money-weighted figure, cut by month or quarter, with the paid invoices
  behind it on `--export`.

## [0.8.79] - 2026-12-30

### Changed

- The parsers for `import` and `export` moved to `cli/commands/exchange_parsers.py`,
  away from the handlers that do the writing.
- The payment term and the two date questions a report asks (was it due inside a
  window, had it gone out by a moment) moved to `domain/invoicing_terms.py`, away from
  the invoice lifecycle they were sharing a file with.

## [0.8.78] - 2026-12-30

- The three steps every import command shares (read the file, report the rows, say what
  happened) moved to `cli/commands/exchange_imports.py`.


- The void rule and its preview moved to `domain/invoicing_void.py`, so the invoice module
  no longer carries the question of taking a bill back.


- The statement, its cuts and the receipt trail moved to
  `services/exchange_export_statement.py`, away from the register exports.


- The invoice cuts (month, quarter, per carrier) moved to `services/invoicing_cuts.py`, away
  from the commands that draft, issue and void an invoice.


- The detention report's four cuts moved to `cli/commands/reports_detention_cuts.py`, away
  from the plain report.


- The exposure rows and the dwell cut moved to `domain/reports_exposure.py`, away from the
  roll-ups read backwards from a bill.


### Changed
- The remittance advices moved to `cli/commands/payment_remittances.py`, away from the receipt
  screen they were sharing a file with.
- Closing every site in one pass now refuses a month that has not begun, the same
  rule the one-site close already kept.

## [0.8.77] - 2026-12-29

- The credit list, the per-invoice view and the JSON row moved to
  `cli/commands/credits_readers.py`, away from the commands that raise and reverse a note.


### Changed
- The invoice list and history moved to `cli/commands/invoices_readers.py`, with the
  end-of-day rule they share.


### Changed
- The receipts and gate-event imports moved to `services/exchange_imports_money.py`, away
  from the register imports they were sharing a file with.


### Fixed
- An invoice with a refund against it could still be voided, leaving money sent back on a
  withdrawn bill for the money check to find. A refund blocks the void the way applied money
  already did, and the preview says so first.


### Fixed
- `contract quote` priced a withdrawn contract's terms, which no invoice will ever charge. A
  void contract is refused now; a draft is still quoted, because the desk prices terms before
  signing them.


### Changed
- The due calendar (`DueRow`, `due_by_month`, `due_by_carrier`) moved to
  `domain/reports_money_due.py`, away from the money rows read backwards.


### Fixed
- A report asked for a page (`--out`) and a CSV (`--export`) at once used to write one and
  quietly drop the other. Fifteen commands now refuse the pair through
  `reports_shared.one_output`, the way the pending-dispute report already did.


## [0.8.76] - 2026-12-29

### Changed
- The statement's week, month and quarter cuts moved to `domain/statements_periods.py`, away
  from the statement a carrier is sent.


### Changed
- The "one cut at a time" check is `reports_shared.one_cut`, called by the cash, credits,
  dues, held-money and dispute commands instead of being written at each of them.

- The statement-against-invoices comparison lives in `services/drift.py`, read by
  `report drift` and by the money check, which each used to work out for themselves.

- The payment, settlement, integrity, digest, detention and report paths ask `charged`
  instead of comparing `OWING_STATUSES` themselves, so "was this invoice charged" is one
  question with one answer.

- A carrier statement's held balance reads `unapplied_receipts`, the same remainder the held
  report prints, instead of recomputing what each receipt still holds.

- The two ageing views read one set of invoices and outstanding figures
  (`reports_carriers._aging_inputs`), instead of each building the same list.

- `CREDITABLE_STATUSES` is the same rule as `invoicing.charged` rather than a second list of
  statuses, so a credit and a receipt ask one question about an invoice.

- A credit note's amount goes through `positive_cents` like every other money path, instead
  of parsing and checking the amount a second time inside `draft_credit`.

- "Does this invoice still count" is now two named rules in `domain/invoicing.py`
  (`stands`, `charged`). The tax, line-mix, detention, unbilled, contract and planning paths
  call them instead of each spelling the void comparison, so a report added later inherits it.

- "The carrier's account must be open" is now one function in `services/accounts.py`, called
  by the booking writer, the shipment writer and the CSV import behind them, instead of a
  check copied into each caller.


## [0.8.75] - 2026-12-29

### Changed
- `payment spread` and `payment unapply` moved to `cli/commands/payments_receipt.py`, so the
  two actions that work on an existing receipt sit apart from the ones that settle from it.

- The credit readers moved to `services/credits_reports.py`: the list, the per-carrier
  roll-up and the month cut now sit together, away from the writes.

- The holding, ageing and unapplied CSV files moved to
  `services/exchange_export_held.py`, away from the receipt and refund files.

- The credit, ageing and dispute CSV exports moved to
  `services/exchange_export_rollups.py`, with the column headers they print.


### Fixed
- `report unbilled` counted a void invoice's lines as covering the visit, so a stay whose
  bill was taken back dropped off the shortfall. It now reads a void invoice the way the tax
  and detention reports do: it covers nothing.


## [0.8.74] - 2026-12-29

### Fixed
- Deactivating a carrier was refused while it had a live booking but allowed while it still
  had freight coming. Both are the same expectation now, and the shipment reference is named.

- Registering a shipment for a deactivated carrier was accepted while booking the same
  carrier was refused. Both paths now say the account is inactive.

### Changed
- The three-line "arrival day in the site's clock" reader was copied in three command
  modules; it now lives once in `cli/commands/payment_views.py` and the copies are gone.

## [0.8.73] - 2026-12-29

### Changed
- The aging trend moved to `cli/commands/reports_aging_trend.py`, so the month and quarter
  cuts sit together and the site-today screens stayed in `cli/commands/reports_aging.py`.

- Detention per carrier moved to `domain/detention_carriers.py`, so the site-wide detention
  roll-ups no longer carry the collections cut in the same file.

- The pending-dispute screens moved to `cli/commands/disputes_pending.py`, with the table,
  the two cuts and the JSON row beside each other instead of beside the writes.

- The dispute roll-ups and the acceptance preview moved to `services/disputes_rollups.py`,
  leaving the open, accept, reject and withdraw writes in `services/disputes.py`.

- The cash and refund reports moved from `services/reports.py` to
  `services/reports_refunds.py`, which is where both sides of the receipts table now live;
  the owed reports stayed behind.

- The yard reports split: the load profile (`report peak`) moved to
  `cli/commands/reports_yard_peak.py` and the yard-time pages (dwell, exposure, overstay) to
  `cli/commands/reports_yard_detention.py`, each with its own tests.

- `payment settle`, `payment spread` and `payment unapply` moved to
  `cli/commands/payments_apply.py`, with the dry-run previews next to the writes they
  describe.

- The owed-money pages (forecast, late months, cash months, carrier sheet, receipt
  position) moved to `domain/documents_position_dues.py`, so the held-money and portfolio
  pages are no longer in the same file as the due-date tables.

- `domain/reports_money.py` split: the month, quarter and week cuts moved to
  `domain/reports_money_cash.py` and the first-day rules they share to
  `domain/reports_money_dates.py`, each with its own tests. One net rule for a period:
  receipts less refunds, with the held part beside it.

## [0.8.72] - 2026-12-29

### Added
- Paired tests for the modules the last rounds split out: `tests/unit/test_reports_billing.py`,
  `tests/unit/test_reports_carriers.py` and `tests/unit/test_payments_receipts.py`. A split now
  ships its own test file with it, so the suite grows with the modules instead of lagging.

## [0.8.71] - 2026-12-29

### Changed
- The per-carrier reports moved out of `services/reports.py` into `services/reports_carriers.py`:
  the aging by carrier and the scorecard. Same figures; every source module is now under 500
  lines except `services/reports.py` itself, which is down to 451.

### Changed
- The invoice commands that move money moved out of `cli/commands/invoices.py` into
  `cli/commands/invoices_actions.py`: show, issue, pay, the pay preview, void and the void
  preview. Same commands, same figures.

### Changed
- The dispute and reconciliation files moved out of `services/exchange_export_position.py` into
  `services/exchange_export_disputes.py`. Same files, same columns.

### Changed
- The receipt readers moved out of `services/payments.py` into `services/payments_receipts.py`:
  the trail, what is unapplied, what is held per carrier and per month, and the remittance. Same
  figures; the payment use cases are down to 403 lines.

### Changed
- The billing-period rows moved out of `domain/reports.py` into `domain/reports_billing.py`: what
  each line billed, the tax, the credit notes, the drafts nobody issued and the stays nobody
  billed. Same arithmetic; the yard rows are down to 375 lines.

### Added
- `report credits --by-reason` totals the credit notes of a period by the reason they were given,
  costliest first. The list says what went back; this says which reason is costing the site.

### Changed
- The statement command moved out of `cli/commands/reports_money.py` into
  `cli/commands/reports_statement.py`, with the JSON payload in its own function. Same command,
  same figures; the money reports are down to 454 lines.

### Changed
- The billing-period reports moved out of `services/reports.py` into
  `services/reports_billing.py`: the unissued drafts, the stays nobody billed, the tax and the
  credit notes. Same figures; the money reports are down to 567 lines.

## [0.8.70] - 2026-12-29

### Changed
- The credit list's two cuts moved out of `cli/commands/credits.py` into
  `cli/commands/credits_cuts.py`: per carrier and per month, with the filters both share. Same
  commands, same figures.

### Added
- `door close` also refuses a door a standing weekly booking still points at, naming how many.
  The template keeps asking for that door every week, so taking it out of service turns every
  one of those bookings into a refusal the carrier finds out about week by week.

### Added
- `report unbilled --facility --start --end` lists the stays that finished inside the period and
  no invoice line covers, with the trailer, the carrier, the departure and the dwell. The work was
  done and nothing was raised for it, and no report that reads invoices can see that. `--export`
  writes the list as CSV, and `report lines --export` does the same for the line mix.

### Changed
- The money files moved out of `services/exchange_export.py` into
  `services/exchange_export_money.py`: receipts, refunds, credits, money held, aging and what is
  unapplied. Same files and same columns; the export module is down to 415 lines.

### Added
- `report lines --facility --start --end` says what each kind of invoice line billed in a period:
  how many lines, how many minutes and how much money. A site that prices its detention terms
  can finally see how much of the bill the detention actually is. Void invoices are left out.

### Changed
- The billing-period money reports moved out of `cli/commands/reports_money.py` into
  `cli/commands/reports_billing.py`: the tax figure, the credit notes and the unissued drafts.
  Same commands, same figures.

### Changed
- The money check split: its codes live in `services/integrity_codes.py`, the shape it reports
  in `services/integrity_types.py`, and the refund and credit rules in
  `services/integrity_refunds.py`. Same rules, same codes, same findings.

## [0.8.69] - 2026-12-29

### Added
- `report tax --facility --start --end` is the filing figure: the sales tax billed in the period
  and the subtotal it was charged on, taken from issued invoices only. A void invoice was never
  charged and a draft has not been charged yet, so neither is counted. `report tax --export` and
  `report credits --export` write the same figures as CSV for the accountant.

### Changed
- The scorecard, due, invoice-carrier and dispute exports moved out of
  `services/exchange_export_position.py` into `services/exchange_export_cuts.py`. Same files and
  same columns; the position exports are down to 538 lines.

### Added
- `report credits --facility --start --end` lists the credit notes raised in a period with the
  invoice each one reduced, the amount, the reason and, for a note that was taken back, when.
  A reversed note stays on the list, because the question is what was given away in the month.

### Added
- `report stale-drafts --facility --as-of` lists the draft invoices nobody has issued, oldest
  first, with the carrier, the period, the age and the total. A draft bills nothing and shows on
  no issued-invoice report, so money the site has worked for can sit there unseen; `--days` sets
  how long a draft may sit before it is listed (default seven).

### Added
- `facility hours set` refuses hours that would leave a live booking outside them, naming how
  many and when the first one opens. A booking is checked against the hours when it is made;
  changing the hours afterwards is what turns it into a truck at a shut gate.

### Changed
- The invoice list's three cuts moved out of `cli/commands/invoices.py` into
  `cli/commands/invoices_cuts.py`: per carrier, per month and per quarter. Same commands and
  same figures; `invoices.py` is down to 510 lines.

### Changed
- `services/reports.py` split: the yard reports moved to `services/reports_doors.py` (booked
  minutes, the hour profile, dwell, empty doors, the bookings the calendar no longer fits and the
  carrier accounts that share a contact detail). Same commands and same figures.

## [0.8.68] - 2026-12-29

### Added
- `report off-hours --facility --start --end` lists the live bookings that no longer fit the
  site's own calendar, on a closed day or outside the opening hours set after the booking was
  made, with the reason beside each one. A booking is checked when it is made; this asks again.
  `--export` writes the list as CSV for the desk that has to move them.

### Added
- `report duplicates` lists carrier accounts that share a contact email or an SCAC. Two accounts
  for one company split its money across two statements and its detention across two sets of
  terms; the report names the shared detail and the accounts behind it.

### Added
- `report dormant --facility --as-of` lists the doors that took no booking at all in the last
  thirty days, which is the list a site reads before closing a position or reopening one.
  `--days` moves the window; the rows come from the same idle-day calculation `report idle`
  prints, filtered to the doors with nothing booked.

### Added
- `contract void` refuses terms that have already priced an issued invoice, naming the invoice
  and its period. Voiding them afterwards would leave the bill and the terms behind it
  disagreeing; a new contract covers what comes next.

### Added
- `facility closure add` refuses a day that still has live bookings on it, naming how many and
  when the first window opens. Shutting a site over a booking leaves a truck at a locked gate;
  the day closes once the bookings are moved or cancelled.

### Changed
- `domain/reports_money.py` split: the aging bands and their rollups moved to
  `domain/reports_money_aging.py`, the refund cuts and the refund summary to
  `domain/reports_money_refunds.py`. One import path changed for the callers; no figure did.

### Changed
- The yard reports moved out of `cli/commands/reports.py` into `cli/commands/reports_yard.py`:
  utilization, the hour profile, dwell, what is accruing, the empty days and the overstay list.
  Same commands and same figures; the module that registers the report group is readable again.

## [0.8.67] - 2026-12-29

### Changed
- The settlement use cases moved out of `services/payments.py` into
  `services/payments_settle.py`: paying an invoice out of a carrier's money on account, the
  preview that shows the same plan, and the carrier sweep. The preview and the write still
  read one plan, and `services/payments.py` is down to 565 lines.

### Added
- `report overstay --facility --as-of` is the chase list: the trailers still in the yard whose
  stay has already passed their contract's free time, with the free minutes beside the dwell and
  the detention accrued so far, furthest past free time first. `report exposure` still prices
  every trailer on site; this keeps only the ones already costing their carrier money. The free
  minutes ride on the exposure rows, so the stay is priced by `charge_for` once.

### Added
- `report idle --facility --start --end` counts the days each door sat with nothing booked,
  the longest empty stretch in one go and the minutes that did get booked, counted in the
  site's own clock. Booked minutes say how full a month was; this says which position stood
  empty for a week. `--export` writes it as CSV.

## [0.8.66] - 2026-12-29

### Added
- `carrier deactivate` refuses while live bookings are still open on the account, naming how
  many and when the first window starts. Closing the account under a truck that is still
  coming leaves a booking nobody can bill or answer.

### Added
- `door close` refuses to take a position out of service while live bookings are still on it,
  naming how many there are and when the first window opens. A truck that arrives to find its
  door in maintenance is the failure this stops: the office moves the bookings first, then the
  door goes down.

### Changed
- The position pages split again: the per-month and per-carrier rollups of credits, aging and
  invoices moved from `domain/documents_position.py` into `domain/documents_position_rollups.py`.
  Same pages, same figures; `documents_position.py` is down to 485 lines.

### Changed
- The fixed-width page helpers moved out of `domain/documents.py` into `domain/documents_layout.py`,
  and the detention and ledger page families now live in `domain/documents_detention.py` and
  `domain/documents_ledger.py`. No page renders differently; the module that carriers' statements
  and receipts are built from is small enough to read in one sitting again.

## [0.8.65] - 2026-12-29

### Changed
- A cancelled booking is pinned as unbillable: drafting the month after a carrier gave a window
  back is refused with "no completed visits", and a gate arrival recorded against the cancelled
  window does not make it billable either. A cancelled window is one the carrier returned, so
  there is no stay behind it to charge for.

### Changed
- `payment settle --dry-run` is pinned by tests: it answers with what it would settle while the
  invoice's outstanding figure, the receipt's unallocated figure and the money check all stay
  where they were, and the real settle afterwards moves the money. A preview that moves money
  is worse than no preview, because the operator has already decided by the time it runs.

## [0.8.64] - 2026-12-29

### Added
- `import receipts` loads money that arrived back into a site as money on account, so the
  deposits a site is holding survive a move to a new database. A receipt that was applied to a
  bill is rejected row by row rather than imported: its allocations are what make it that
  receipt, they are not in the file, and importing it would show the site holding money an
  invoice had already spent.

### Changed
- Reversing a credit note is pinned by tests: the first reversal puts the money back on the
  bill, the second is refused so the invoice cannot be given the same money twice, and the
  reversed note keeps its number while leaving the live list.

## [0.8.63] - 2026-12-29

### Changed
- The contracts export and import are pinned against each other: every term of the rate card -
  free minutes, per diem, increment, cap - arrives in the second yard unchanged, and a card
  naming a carrier the yard does not have is rejected rather than created.

### Added
- `export shipments` writes a site's freight in the columns `import shipments` reads. The import
  side has been there since the first week a site arrives with its load list in a spreadsheet,
  and the export side was missing, so the file could only ever go one way.

### Changed
- The appointments export and import are pinned against each other: the file carries exactly
  the columns the importer reads, a week of bookings moves to a second yard with the same
  window starts, and a file that would double-book a door is rejected row by row with the
  bookings already on the yard left alone.

## [0.8.62] - 2026-12-29

### Changed
- `payment unapply` is pinned by tests: taking back more than the invoice holds from that
  receipt is refused, taking back what was applied puts the money on account and the invoice
  owing again, a second unapply of the same money is refused, and the freed money can then be
  refunded. It is the one command that walks money backwards, so both bounds need a test.

### Changed
- The doors import is pinned by tests: a duplicate code is reported and the good rows still
  land, importing the same file twice does not double the yard, a door kind the site does not
  know is rejected, a file missing a column stops before any row lands, and a file that is not
  there is refused by name. Import is the one command that writes a whole file at once, so the
  question it has to answer is what happens to the rest of the file when one row is wrong.

### Fixed
- `report close` refuses a month that has not begun. A close is the record of a month that
  happened, and a pack for a month still in the future is dated after today with no report
  behind it to fill; the month still running can be closed, because its pack is dated today.
  The refusal names the month and nothing is written.

### Added
- `export gate-events` writes the events themselves, in the columns `import gate-events` reads,
  so a yard can be rebuilt from the file a site already keeps. The visits export pairs an
  arrival with its departure for a person to read, which is not something an event importer
  can load, so the two directions had no file in common.

### Fixed
- `import gate-events --facility` rebuilds the yard at the site being loaded instead of the
  site named inside the file, which is the same re-target the doors import needed.

## [0.8.61] - 2026-12-29

### Fixed
- `import doors --facility` loads a doors file into the site being built instead of the site
  named inside it. A doors export carries the facility identifier it came from, and a new
  database has no such site, so the file a site exported was a file no other site could
  import: every row was rejected with a duplicate code once the identifier did not match.
  With the flag, the export a site already writes is the import a new site needs.

### Changed
- The money and booking suites now pin the refusals an operator relies on: a refund cannot go
  past what the receipt still holds, money already spent on a bill is not the receipt's to send
  back, one dock cannot be promised to two carriers at once, a live visit cannot be booked onto a
  yard space, and a window shorter than the minimum, longer than the maximum, or ending before it
  starts is refused. None of these guards had a test, so nothing stopped a refactor dropping one.

### Changed
- The money suite now pins the refusals an operator relies on: an invoice with money applied
  cannot be voided, a voided invoice takes no credit and no further receipt, and every command
  that takes an amount refuses a negative or a zero at the parser. None of these guards had a
  test before, so nothing stopped a refactor from quietly dropping one.

## [0.8.60] - 2026-12-29

### Fixed
- A departure that cannot be paired with an arrival now says which of the three things went
  wrong instead of always claiming no arrival was recorded. A trailer whose arrival was keyed
  later than its departure is told both times and that the departure needs correcting, and a
  trailer that already left is told when it left and that a second stay needs its own arrival.
  The old message sent an operator hunting for an arrival that was already on the screen, and
  the second arrival they recorded was refused too.

## [0.8.59] - 2026-12-29

### Added
- `invoice list --by-quarter` shows what a site billed at each of the last few quarter starts,
  with what is still owed on it, which is the cut a board asks for. The quarter groups the same
  invoices the month trend reads and keeps the same rule about drafts and void bills, so a
  quarter is exactly the months inside it; `--quarters` sets how many closes it covers, and
  asking for two trend cuts at once is refused by name.

### Added
- `report aging --by-quarter` shows the age bands at each of the last few quarter ends, which is
  the shape a board reads the money in. Each row is one run of the ageing calculation the daily
  report uses at the last instant of that quarter, so a quarter row is what the report would
  have said that day rather than a second rule, and `--quarters` sets how many closes it covers.
  The trend now writes itself through one function for both cuts, and the ageing commands moved
  to their own module so the money commands stay a screen long.

### Added
- `report statement --by-quarter` cuts one carrier's account at the calendar quarter, so the
  account can be sent the way a board reads it. The quarter comes from the same gathering the
  period statement and the other two cuts use, with the quarter's first day as the bucket, so
  the quarters add up to the months and the last one closes on the statement's own balance.
  Asking for two cuts at once is refused by name.

### Added
- `report refunds --by-quarter` reads the money a site sent back four times a year, on the same
  loop the week and month cuts use with the quarter as the bucket, so a quarter is exactly the
  months inside it and the three cuts total the same. Asking for two cuts at once is refused by
  name, and `--out` stays with the month page it writes.

### Added
- `report cash --by-quarter` reads a year of movement four times instead of twelve, which is the
  cut a board pack asks for. The quarter cut and the month cut run the same loop with a different
  bucket, so a quarter is exactly the three months inside it, and the two cuts total the same.
  `--by-month` and `--by-quarter` together are refused by name, and `--out` stays with the month
  page because that is the page it writes.

## [0.8.58] - 2026-12-29

### Added
- `report dwell --by-month` counts dwell month by month from the arrivals in the window, so a
  site can say whether a carrier's stays are getting longer rather than quoting an average over
  six months. The months come from the same visits the window reads, so they hold every visit the
  window holds, and `--export` writes the cut with the month on each row. A month nobody arrived
  in does not appear.

### Added
- `report scorecard --by-month` scores each calendar month on its own, so a site can say whether
  a carrier is getting better rather than what its average was. The months are cut from the same
  rows the single window scores and come through the same function, so they add up to the window
  exactly, and `--export` writes the cut with the month on every row. A month nobody booked in
  does not appear, and `--out` is refused by name because the page is written for one window.

### Added
- `report dwell --export` and `report exposure --export` write the dwell table and what is
  accruing on site as CSV. `report exposure --by-carrier --export` writes the rolled-up cut, so
  the file a site sends a carrier carries the carrier's totals rather than one row per trailer.
  A yard with nothing standing writes the header alone instead of an empty file.

### Added
- `report utilization --export` and `report peak --export` write the two door reports as CSV, so
  the utilization table a site takes to a staffing meeting and the hour-by-hour load profile a
  planner sets the hours from can leave as files. `report peak --by-weekday --export` keeps the
  weekday each hour belongs to, and a door nobody booked still appears with its zero minutes
  rather than dropping out of the file.

### Added
- `report detention --by-quarter` cuts the detention a site billed by the calendar quarter the
  trailer left, for the review a site holds four times a year. The quarter is three calendar
  months, so it is exactly the sum of the months inside it, and the cut comes as a table, a page
  or CSV. Asking for two cuts at once is refused by name.

### Added
- `credit list --reversed` narrows the list, the sheet and the CSV to the notes the site took
  back, which is the other question a bookkeeper asks of the same list. Asking for it beside a
  roll-up is refused by name rather than silently ignored.

### Added
- `report close --all-sites` closes a month for every site at once: one folder per site code,
  each with its own pages, and a cover comparing the yards with the group's totals. A group that
  runs more than one yard files a month in one command, and the group total is the sum of what
  the sites say rather than a second calculation.

### Added
- `dispute pending --by-month` adds the open objections up by the month they were raised in, the
  oldest month first, with the age of the oldest one beside it, as a table, a page or CSV. An
  old month still holding contested money is the one an office has not finished with.

### Added
- `invoice list --by-carrier` shows what each carrier was billed at a site, how many bills that
  was, what is still owed and what settled, the account that owes the most first, as a table, a
  page or CSV. The outstanding figures are the ones the aging report totals, so the roll-up and
  the aging report cannot disagree about what the site is owed.

## [0.8.57] - 2026-12-29

### Changed
- `report close` now files what the month billed beside the aging, the held money and the
  credits, with the figure on the cover, so the folder answers "what did we bill and what came
  in" without opening a second report.

### Fixed
- `report aging --by-month` ignored `--carrier` and showed the whole site's age bands whatever
  account was asked for. The filter now reaches every month end, so a carrier's trend is that
  carrier's money.

### Fixed
- `invoice list --by-month` ignored `--carrier` and `--status`: the trend was built from every
  invoice at the site whatever the caller asked for, so a filtered trend silently showed another
  carrier's billing. Both filters now reach the reader, and the test that missed it checks a
  second carrier that billed nothing.

### Changed
- `refund create --dry-run` now says what the refund leaves behind, not only how much would go
  out: an invoice refund shows what the bill would owe and that it goes back to issued, and a
  receipt refund shows how much of the receipt would still be unapplied.

### Added
- `invoice pay --dry-run` shows what would be recorded and what the invoice would still owe,
  including what the bare form means by paying it off. The amount comes from `draft_payment`,
  the check the write makes, so the preview cannot quote a payment the command would refuse.

### Added
- `credit add --dry-run` shows the credit, its tax part and what the invoice would still owe
  before the note is raised. The amount comes from `draft_credit`, the check the write makes,
  so the preview cannot quote a credit the command would refuse.

### Added
- `payment unapply --dry-run` shows what taking part of a receipt back off an invoice would
  leave owing, and whether the invoice would reopen from paid to issued, before anything moves.
  The amount comes from the same check the take-back makes, so the preview cannot offer a
  take-back the command would refuse.

### Added
- `dispute accept --dry-run` shows what accepting a carrier's objection would leave the invoice
  owing before the credit note is written. The credit is checked against the contested amount
  with the comparison the write makes, so the preview cannot offer a credit the command would
  refuse.

### Added
- `payment allocate --dry-run` shows what applying part of a receipt to an invoice would do
  before it does it: the amount, what the invoice would still owe, whether that closes it, and
  what the receipt would have left. The amount comes from `draft_allocation`, the call the
  write makes, so a preview cannot offer an allocation the command would then refuse.

### Fixed
- `invoice list --by-month` counted a voided bill as billed and settled at the same time, so a
  month whose only bill was taken back read as money the site never charged. A void invoice is
  now out of the billing trend, the way it is already out of the aging report, and a paid bill
  still counts as billed with nothing left owed on it.

## [0.8.56] - 2026-12-29

### Added
- `report due --export` writes the due list as CSV from the command the office runs before a
  payment run, instead of sending them to `export due` for the same rows, and with
  `--by-carrier` it writes the per-carrier roll-up the calling sheet prints. The list file is
  the one `export due` writes for the same window and day.

### Added
- `report scorecard --export` writes the booking outcomes per carrier as CSV, with the kept
  share as basis points so a spreadsheet can sort on it instead of reading a formatted
  percentage, and the same figures the table and the page print.

### Added
- `report late --export` writes the late report as CSV, per carrier with the invoices late, what
  they owe, how long the oldest has been late and the charge at the rate given, and the same
  flag with `--by-month` writes the month cut. The outstanding figures are the ones every screen
  reads, so the file and the page cannot disagree about what is owed.

### Added
- `dispute list --invoice --out` writes every objection on one invoice as the page a site
  attaches to a reply: the ones still open beside the ones already answered, with the credit
  each earned and the note that settled it, so a carrier cannot be answered twice about the
  same charge.

### Added
- `report close --export` writes the aging, held and billing figures as CSV beside the close's
  pages, from the same exporters the standalone commands use, so the sheet in the folder and the
  sheet from the command are the same file.

### Fixed
- `report aging --export` printed the table and wrote nothing: the flag was parsed and then
  ignored on the plain cut. It now writes the same rows `export aging` writes for the same day.

### Added
- `invoice list --by-month` shows what a site billed in each of the last months with how many
  invoices that was, what is still owed on them and what settled, so billing and collection are
  read in one place. `--months` sets the window, `--as-of` sets the day the balances are read
  at, and the cut comes as a table, a page or CSV.

### Added
- `dispute pending --by-carrier` adds the open objections up per carrier - how many, how much
  is contested and the age of the oldest - as a table, a page or CSV, the account with the most
  money at stake first. The rows come from the same reader the one-by-one sheet uses, so the
  roll-up cannot count a different set of objections.

### Added
- `report aging --by-month` shows the age bands at each of the last month ends, so a site can
  see whether the money it is owed is the same money or older money: a flat total with a
  growing 90+ band is a site whose carriers are paying more slowly. `--months` sets how far
  back the trend runs, and the cut comes as a table, a page or CSV with each band in its own
  column.

### Added
- `report close --facility --month YYYY-MM --out DIR` closes a site's month in one command: it
  writes the aging page at the month end, whose money is still held, the credits raised in the
  month, and a cover naming the four figures - still owed, held, credited and received - with
  what is in the folder. Every figure comes from the report that already answers it, so the
  close cannot disagree with the reports it is made of, and closing the same month twice
  overwrites the pages instead of nesting a second copy.

### Added
- `credit for-invoice --out` writes the credits against one invoice as the page a site sends
  when a carrier asks why a bill dropped: the bill, what was credited and why, the tax part,
  any note that was taken back, and what the invoice still owes, taken from the one place that
  answers a balance.

## [0.8.55] - 2026-12-29

### Added
- `payment unapplied --by-month --out` writes the month cut of held money as the page a site
  keeps: what each month still holds, how many receipts that is, and how long the oldest one
  has been sitting there. The month cut was the one view of held money with no page, and the
  command refused `--out` outright when it was asked for.

### Added
- `credit list --by-month --out` and `credit list --by-carrier --out` write the two roll-ups as
  pages: the notes and the tax part per month or per carrier, with the take-backs counted
  beside them, so the month the site closes its books with and the sheet it files agree.

## [0.8.54] - 2026-12-29

### Added
- `report reconciliation --export` and `report facility-reconciliation --export` write the cash
  as CSV, per carrier or week by week, with the net and what is still held. The rows come from
  the same report the table and the page read, so a week on the file and the same week on the
  screen are one set of figures.
- `report statement --export` writes a carrier's statement as CSV, the movements with the
  balance after each, and `--by-week --export` / `--by-month --export` write the cuts with the
  balance each period opened and closed on. The movements file is the one `export statement`
  writes, so a report and an export of the same window cannot disagree.
- `dispute pending --out` writes the open objections as the sheet an office works down with the
  carriers: the invoice, who is contesting it, the day it was opened, how many days it has
  waited, what is contested and why. `--export` writes the same rows as CSV, `--facility`
  narrows the list to one site and `--as-of` counts the age to a day rather than to today.
- `export contracts` writes a facility's rate cards to CSV in the columns `import contracts`
  reads, and `export doors` does the same for the doors, so a site opening a second yard loads
  the first one's rates and door codes instead of retyping them. A rate sheet lands as drafts,
  as any imported sheet does.
- `credit list --out` writes the credit notes as the sheet a site files with the bills they
  reduced: the note, the bill, the day it was agreed, the amount, the tax part beside it and
  whether it was taken back. A taken-back note stays on the sheet because the document may
  already be with the carrier.
- `report due --by-carrier --out` writes the per-carrier roll-up as the calling sheet a site
  works from: how many bills each carrier has falling due, how soon the first one does and what
  they come to, the nearest date first because that is the order the calls happen in.

## [0.8.53] - 2026-12-29

### Added
- `report cash --by-month --out` writes the month cut as the page a bookkeeper closes the month
  with: what came in and went out in each month, the net, and the money still held beside it,
  because cash in hand is not the same as money the site may keep.

### Added
- `payment unapplied --by-month --export` writes the month cut as CSV, from the reader the table
  prints, so the file a bookkeeper ages the held money in cannot hold a month the screen does
  not. `--out` stays the carrier page and says so when it is asked for the month cut.

### Added
- `report refunds --by-month --out` writes the month cut as the page a site files with its
  books: what went back in each month and how much of it came out of money on account, because
  one reopens a bill and the other hands back a deposit nobody charged for.

### Added
- `report late --by-month --out` writes the month cut as the page a collection meeting works
  from: the day it was taken, the rate the charge is computed at, what each month's bills still
  owe and the charge on them, oldest month first.

### Added
- `report due --by-month --out` writes the forecast as a page the site shows its bank or owner:
  the day it was made, how far ahead it looks, and what each month is expected to bring. The
  rows are the ones the forecast table prints, so the page and the screen cannot disagree.

### Added
- `report detention --by-carrier --by-month` cuts each carrier's billed detention into the
  months its trailers left in, so a site billing several carriers sees who owes which month.
  It is the loop the week and month cuts already use, so a carrier's months add up to the same
  money the month total shows; asking for `--by-carrier` without `--by-month` is refused.

### Added
- `report aging --by-carrier --export` writes the per-carrier age table as CSV, one row per
  carrier with the site's own bands as columns and the total beside them, from the reader the
  table prints, so a file cannot put money in a band the screen does not.

### Added
- `credit list --by-month --export` and `--by-carrier --export` write the roll-ups as CSV,
  from the readers the tables print, so the file a bookkeeper closes the month in cannot hold
  a credit the screen does not. Both cuts used to refuse an export; they now write it.

### Added
- `payment show --out` writes one receipt's position as a page a carrier can be sent: the
  cheque, the invoices it settled, the money sent back off it and what is still held. The rows
  are the ones the screen prints, so the page and the screen cannot quote different figures for
  the same cheque.

### Fixed
- `payment show` read the receipt's refunds twice. It now reads them once; the output is
  unchanged, and the second read was a wasted query on every call.

### Added
- `invoice list --export` writes the filtered list as CSV with the columns `export invoices`
  uses, from the same `list_invoices` reader the table uses, so a filtered sheet and the
  whole-facility export cannot disagree about an invoice.

## [0.8.52] - 2026-12-29

### Added
- `refund list --export` writes the refunds against one invoice or one receipt as CSV, from the
  same two readers the table uses, so a file sent to a carrier cannot name a refund the screen
  does not show.

### Added
- `report exposure --out` writes what detention is accruing on the trailers still standing on
  site as a page: the moment it was taken, each trailer with its carrier, how long it has
  stood, what it would be charged if it left then, and the site's exposure at the foot. The
  rows are the ones the table prints, so the page and the screen cannot total differently.

### Added
- `money check --summary` counts the findings per rule, in the order the checks run, because
  forty rows of one code is one problem seen forty times. `--out` writes the findings as the
  sheet the office works down, grouped the same way, with the subject and detail of each row.
  Both keep the exit status the plain check uses, so a script sees the same verdict.

### Added
- `invoice history --export` writes one invoice's trail as CSV: every movement, its kind and
  reference, and the balance it left. The rows come from
  `services.invoice_history.history_for_invoice`, the reader the table and the page use, so the
  file a carrier is sent cannot carry a balance the page does not show.

### Added
- `report drift --export` writes the statement-against-invoices comparison as CSV, one row per
  carrier, from `services.reports.drift_report`, so the file an accountant works in cannot show
  a difference the screen does not.

### Added
- `report late --by-month` groups the overdue money by the month each bill fell due in, with
  the charge beside it, so the office can see how far back the unpaid bills go. The cut reads
  the rows `report late` prints, so the two cannot count different invoices, and the charge
  follows the rate the report was asked for.

### Added
- `money check` names `credits_beyond_invoice_total`: an invoice whose credit notes add up to
  more than it was ever billed for. `credit add` refuses the note that would take a bill below
  zero, so a stored row like that is a backfill or two offices crediting one bill, and the
  extra money has nowhere to sit.

### Added
- `invoice list --out` writes a filtered list as the sheet the office works down: a line per
  invoice with its status, period and balance, a heading that says what the filter was, and the
  billed and still-owed totals at the foot. The row is built once by
  `domain.documents_lists.invoice_list_line`, so the table, the JSON and the sheet cannot show a
  different balance for the same invoice.

### Added
- `report refunds --by-month` cuts the money sent back into the calendar months it went out
  in, in the site's clock, with the part that came out of money on account beside it. The week
  cut and the month cut are one loop in `domain.reports_money._refund_totals`, so a month is
  exactly the sum of the weeks inside it.

### Added
- `report due --by-month` reads the forward window as a forecast: how many invoices fall due
  in each calendar month and what they come to, in the site's clock. The rows are the ones the
  calling sheet prints, gathered by `domain.reports_money.due_by_month`, so the forecast and
  the list cannot count different invoices.

## [0.8.51] - 2026-12-29

### Added
- `credit list --by-carrier` adds the credit notes up per carrier, largest credit first, with
  the tax part, the net and the take-backs beside it. It reads `list_credits` for the same
  filters, so it and the list cannot hold different credits, and asking for the month cut and
  the carrier cut at once is refused rather than silently picking one.

### Added
- `payment unapplied --by-month` cuts the held money by the month each cheque arrived in, with
  how many receipts and how long the oldest in that month has sat. The month is the month the
  money landed, not the month the report is read, because the question is how old the money is;
  the cut reads `unapplied_receipts`, the reader the list prints.

### Added
- `report drift --out` writes the statement-against-invoices comparison as a page: a line per
  carrier, the statement and invoice figures behind a difference that is not zero, and a last
  line that says whether the books agree at all. `--as-of` dates the page, because a comparison
  printed today and filed with last month's papers has to say which day it was made.

### Added
- `report portfolio --out` writes every site's position as one page - what each site is owed,
  how much of it is late, its disputes and the trailers standing there, with the totals at the
  foot - and `--export` writes the same rows as CSV. Both read `services.portfolio.portfolio`,
  the reader the table uses, so the page, the file and the screen cannot disagree about a site.

### Added
- `money check` names `credit_tax_mismatch`: a stored credit note whose tax part is not the
  share its invoice charges on that amount. `credit add` always splits with
  `domain.credits.tax_share_cents`, so a note that does not was written some other way and
  would leave the note and the bill not netting.

### Added
- `credit list --by-month` adds the credit notes up by the month each was agreed in, in the
  site's clock, with the tax part, the net and how many of them were later taken back. The
  roll-up reads `list_credits` for the same filters, so it and the list cannot hold different
  credits, and a note taken back in April stays in the March it was raised in.

### Added
- `report statement --by-month` cuts one carrier's account into the calendar months its
  movements fell in, in the site's clock, each with its own opening and closing balance. The
  week cut and the month cut gather the statement's own lines through one function, so a month
  holds exactly the movements of the weeks inside it and the last month ends on the balance the
  statement itself shows.

### Added
- `report detention --by-month` cuts billed detention into the calendar months the trailers
  left in, in the site's clock, as a table, a page or CSV. The week cut and the month cut are
  now built by one loop in `domain.reports_money`, so a month is exactly the sum of the weeks
  inside it, and both read one `_detention_inputs`, so a month cannot count a visit the week
  cut missed.

### Added
- `invoice remind --dry-run` says which letters a run would write - the carrier, how many
  invoices, the overdue total, the oldest bill's age and the file name - and writes none, so a
  batch can be checked before it leaves the office. `--show` prints one carrier's letter to the
  screen for the same reason, and neither needs a directory to be configured first.

### Added
- `payment unapplied --by-carrier` rolls the money a site is holding up per carrier: how much,
  how many receipts, and how many days the oldest has sat there, with `--out` for the page the
  office keeps and `--export` for the same rows as CSV. The roll-up is built from
  `unapplied_receipts`, the reader the plain list prints, so the two can never hold different
  money, and `--as-of` counts the ages to a day that is not today.

## [0.8.50] - 2026-12-29

### Added
- `payment remittance --by-carrier ... --out` writes the carrier's month as one summary page:
  the window, a block per cheque with the invoices it settled, and the applied, held and
  received totals. `--export` writes the same cheques as CSV, one row each. Both read
  `services.payments.remittances_for_carrier`, the reader the list already uses, so the page,
  the file and the screen cannot carry different figures.

## [0.8.49] - 2026-12-29

### Added
- `payment remittance --by-carrier` lists every receipt one carrier sent inside a window of
  arrival days, with the amount, what each cheque applied, what it still holds and the
  invoices it settled. Each row is the same advice `--id` prints, read through one reader, so
  a carrier's month and a single cheque cannot disagree. The window counts the day the money
  arrived, in `domain.payments.received_within`, so a cheque that cleared on the last day of
  March is in March even when the office typed it in April.

## [0.8.48] - 2026-12-29

### Added
- `credit reverse --dry-run` says what taking a credit note back would leave the invoice
  owing, and whether the invoice reopens, without moving anything. The preview and the write
  read the note through one plan, so the two cannot disagree.

## [0.8.47] - 2026-12-29

### Added
- `report cash --by-month` groups a site's money by the calendar month it landed in, in the
  site's own clock, with the net and what is still held beside it. The rows are the ones the
  period table prints and the net is receipts less refunds, the rule the weekly view follows.

## [0.8.46] - 2026-12-29

### Added
- `report exposure --by-carrier` rolls the trailers still on site up per carrier: how many,
  what they are accruing, and the longest stay. The rows come from the detail report, so the
  roll-up and the trailer list cannot disagree about what the yard is carrying.

### Added
- `refund create --dry-run` says how much would go back and why, and refuses exactly what the
  command would refuse: it runs the same `draft_refund` or `draft_receipt_refund` the write
  runs, so a refund the tool would not allow cannot be previewed as if it would.

### Added
- `payment settle --dry-run` shows which receipts would pay which invoices, and how much,
  before any of it is written. The preview and the command share one reader for the
  receipts and one plan, so the money shown is the money that moves.

### Added
- `invoice remind --carrier` writes one carrier's overdue letter instead of the batch, and
  `--min-days N` holds back accounts whose oldest bill is not that late yet: a site that
  chases on the tenth day does not want the list on the first. Both narrow the same
  `overdue_reminders` the batch already used.

### Added
- `report statement --by-week` cuts one carrier's account into weeks, each with what it was
  billed, credited, paid and refunded, the balance it opened on and the balance it left.
  The weeks are a reading of the statement's own lines, so the last week ends on the
  statement's closing balance rather than on a second calculation.

## [0.8.45] - 2026-12-29

### Added
- `credit list --export PATH` writes the credit notes as CSV, with the day each was agreed,
  its tax and its reversal if it has one. The rows come from `services.credits.list_credits`,
  so the window the table applies is the window the file carries.

### Added
- `credit add --raised-at DAY` and `credit reverse --reversed-at DAY` let a credit note carry
  the day it was agreed or taken back instead of the day somebody typed it. Both services
  already took the moment; the commands simply had no way to pass one, so a note agreed on
  the fifth and entered on the twentieth moved the invoice's balance on the twentieth.
- `credit list --raised-after DAY` and `--raised-before DAY` narrow the list to a window of
  the notes' own dates, both days included. `domain.credits.raised_within` owns the
  boundary, so a note agreed in March is listed in March even when it was typed in April.

## [0.8.44] - 2026-12-28

### Added
- `report refunds --by-week` groups the money sent back into the weeks it went out in, with
  the part that came out of money on account beside the total. The rows are the ones the
  per-carrier report reads, so the two views cannot total differently. The refunds report
  moves to its own module: the money reports file had grown past the one-screen rule.

### Fixed
- `refund create --payment` now dates the refund on the day it was given. `--refunded-at`
  was read by the command and then dropped, so every receipt refund was dated today and
  landed in the wrong week of every report. Before: the refund's `refunded_at` was the
  moment it was recorded. After: the day the operator named.
- `refund create --payment` no longer names the invoice the receipt arrived against. The
  money was never applied to that bill, so naming it put a refund on an invoice whose
  balance had not moved and took the amount out of the `FROM ACCOUNT` column it belongs
  in. Before: `invoice_id` was the receipt's invoice. After: the refund names the receipt
  alone, which is what the service's own docstring already promised.

### Fixed
- `money check` now reports `refund_from_another_account`: a refund drawn from a receipt
  that belongs to another carrier or another site. `refund create --payment` takes both
  from the receipt, so the row comes from a backfill, and it reads as a refund on a
  statement that never received the cheque.

## [0.8.43] - 2026-12-28

### Fixed
- `money check` now reports `refund_without_a_source`: money sent back that names neither
  the invoice nor the receipt behind it. `refund create` asks for one of the two, so the
  row comes from a backfill, and nothing on any screen could show where the money came from.

### Added
- `invoice void --dry-run` shows what a void would do before it does it: the credit notes
  that go with the bill, the receipts that would go back to being held on account, and
  whether money already applied would refuse it. The blocked flag and the command's own
  refusal come from `domain.invoicing.void_blocked`, so the preview cannot promise a void
  that would then fail.

## [0.8.42] - 2026-12-28

### Added
- `report held --export PATH` writes the money on account as CSV, from the same
  `held_report` the table and the page print, so the queue worked in a spreadsheet is the
  queue the tool will apply.

### Added
- `export aging --facility --as-of [--by-carrier] --out PATH` writes the age bands as CSV,
  site-wide or one block per carrier, from the reports the tables print. The site rows
  carry an empty carrier column, which is how a spreadsheet tells the two views apart.

### Added
- `report aging --by-carrier` ages the money per carrier, worst debt first, with each
  carrier's oldest band shown. The bands are `invoice_aging` run over that carrier's
  invoices, so a band total cannot differ from the site report for the same invoice.

## [0.8.41] - 2026-12-28

### Added
- `payment unapplied --export PATH` writes the receipts still holding money as CSV, from
  the same `unapplied_receipts` the screen prints, so the list the office works in a
  spreadsheet is the list the tool shows.

### Added
- `report held --facility --out PATH` writes the money sitting on account as a page, oldest
  first, with the count older than a month. A page is per site, so `--out` without
  `--facility` is refused rather than printing one site's holding under another's name.

### Added
- `report detention --by-week --export PATH` writes the weekly rows as CSV, from the same
  report the table and the page print, so a week shown on screen cannot be missing from
  the spreadsheet the site works the numbers in.

## [0.8.40] - 2026-12-28

### Added
- `report scorecard --out PATH` writes the per-carrier scorecard as a page, with the grace
  it measured lateness by on it: a carrier answering a no-show is shown the same numbers
  and the same rule the office worked from.

### Added
- `money check --codes` lists the rules the check can report and `--code CODE` narrows a
  run to one of them, so a site triaging a single class of fault does not read the rest.
  An unknown code is refused instead of answering with an empty list.

### Added
- `report detention --by-week --out PATH` writes the weekly view as a page, with the
  lines and billable minutes behind each week's money, so a quiet week reads as a clear
  yard rather than as missing paperwork.

### Fixed
- `money check` now reports `credit_after_void`: a credit note dated after the bill it
  reduces was voided. A void is final and `credit add` refuses an invoice that is not
  issued, so only a backfill or a hand edit writes that row; the void's own moment comes
  from the audit trail, which is the only place it survives the invoice row changing.

### Added
- `report detention --by-week` groups billed detention by the week the trailer left, the
  week the clock stopped, rather than by the week the invoice was drawn. A line whose
  gate visit is not in the window falls back to its invoice's period start, and only
  invoices that still stand are counted.

## [0.8.39] - 2026-12-28

### Added
- `report due --by-carrier` rolls the due list up per carrier: how many bills, how much,
  and how soon the first one falls due. The roll-up is built from the same rows the
  detail table prints, so the two totals cannot disagree.

## [0.8.38] - 2026-12-28

### Added
- `invoice list --due-before DAY` and `--due-after DAY` narrow the list to a window of
  due dates, both days included. `domain.invoicing.due_within` owns the boundary rule,
  and a list asked for no window still shows invoices that have no due date yet.

### Added
- `payment remittance --export PATH` writes the advice as CSV, one row per invoice the
  payment settled. It reads the same `remittance_for` the page prints, so the file a
  carrier loads and the page it files cannot carry different figures.

### Added
- `payment spread --dry-run` names the invoices a receipt's remainder would settle and
  the amount against each, and changes nothing. The preview and the write read the
  receipt and the open invoices through one function, so the plan shown is the plan
  that runs.

## [0.8.37] - 2026-12-28

### Added
- `export due --facility --as-of [--carrier] [--within DAYS] --out PATH` writes the due
  list as CSV. It reads `services.reports.due_report`, the same report the table and the
  calling sheet print, so a column added to one cannot be missing from the other.

### Added
- `payment remittance --id [--out PATH]` prints one payment as the advice a carrier
  files against its cheque: the invoices it settled, the amount against each, what
  each still owes, and the part of the money nothing used. `domain.remittance`
  refuses an advice whose parts do not add up to the receipt, because the advice is
  what the carrier reconciles against.

### Added
- `report due --facility --as-of [--within DAYS] [--carrier] [--out PATH]` lists the
  invoices that fall due in the next days with what each still owes, as a table or a
  calling sheet. It is `report late` read forwards: same outstanding figure, the
  window instead of the arrears, and an invoice due today still counts.

## [0.8.36] - 2026-12-28

### Added
- `invoice issue --term DAYS` bills an invoice on the term agreed with that carrier
  instead of the thirty-day default. `domain.invoicing.term_days` is the one rule for
  it, and it refuses a negative term or one longer than a year.

### Added
- `report held` lists the money still sitting on account with the age of each receipt,
  oldest first, and says how many are older than thirty days: a holding is the office's
  own mistake, and the age is what turns the list into a queue.

## [0.8.35] - 2026-12-28

### Added
- `report facility-reconciliation --by-week --out` writes the weekly view as a page:
  each week's net, the total for the period and what is still held from those weeks.

### Added
- `payment history --export` writes a receipt's trail as CSV: the same rows the page
  prints, with what the receipt held after each step, for the sheet an accountant
  keeps beside the cheque.

### Added
- `report drift` prints every carrier's statement against the invoices behind it, with
  the difference and a total, so the comparison `money check` makes in the background
  can be read by a person before a carrier reads it first.

## [0.8.34] - 2026-12-28

### Added
- `report facility-reconciliation --by-week` groups a site's cash into weeks: money in,
  money out, the net and what is still held, with the week starting on the Monday of
  the site's own clock. Without the flag it is the same per-carrier answer as
  `report reconciliation`, scoped to one site.

## [0.8.33] - 2026-12-28

### Added
- `report late --out` writes the same answer as a page, with the grace and the rate it
  was measured at and each invoice's own charge, so the carrier can check the
  arithmetic and the office can defend it.

### Added
- `report late --facility --as-of [--grace] [--rate-bps]` answers what a site asks
  before it charges for late payment: which invoices are past their due date, how late
  and what the charge would be at an annual rate. It posts nothing; `invoice pay` is
  still the only way money moves.

## [0.8.32] - 2026-12-28

### Added
- `report aging --out` writes the aging report as a page: the buckets with their
  counts, and what the site is owed altogether at the foot.

### Added
- `report refunds --out` writes the period as a page: the totals per carrier, how much
  of it came out of money on account, and then each refund with its date and reason.

### Added
- `refund create --refunded-at` dates a refund to the day the money actually left,
  the way `payment receive --received-at` dates a receipt. `domain.refunds.sent_back_on`
  is the one rule, and a future date is refused for the same reason: money cannot go
  back before it goes back.

## [0.8.31] - 2026-12-28

### Added
- `money check` compares each carrier's statement with its invoices over all time and
  names `statement_drift` when they do not end on the same number. The statement is
  what the carrier is sent and the invoice page is what the operator reads, so a
  difference is one the carrier would find first.

### Added
- `payment receive --received-at` dates a receipt to the day the money actually
  landed, which is the date the statement, the cash report and the aging report read.
  A date in the future is refused: a receipt cannot exist before it exists.

## [0.8.30] - 2026-12-28

### Added
- `report reconciliation --out` writes the period's cash as a page a site keeps: each
  carrier's money in, money out and net, with the total net and what is still held on
  account at the foot.

### Added
- `payment history --id [--out]` walks one receipt from the day it arrived: what it
  paid, what went back, and what it held after each step, as a table or as a page to
  send. A carrier disputing a single cheque gets that cheque's story instead of the
  whole account's.

### Added
- `export statement` writes one carrier's account to CSV, one row per movement with
  the balance after it. The rows are the statement's own lines, so a sheet built from
  the file and the page the carrier was sent cannot disagree.

### Added
- `report cash --kind receipt|refund` narrows the report to one direction, and the
  footer totals what came in, what went out, the net and what is still unapplied, so
  the report answers a reconciliation question without a spreadsheet.

### Added
- `invoice issue --apply-held` pays a freshly issued invoice from the money its
  carrier already has on account at that site. A deposit that arrived before the bill
  existed moves the moment the bill exists, through the same allocation rule every
  other payment uses.

### Added
- `invoice show` lists the money the invoice sent back, with the day and the reason,
  and carries the same rows as `refunds` in JSON. The balance already counted them;
  now a call about which payments went home ends on the page the operator has open.

## [0.8.29] - 2026-12-28

### Added
- `report refunds` says how much of each carrier's money came back out of money on
  account rather than off an invoice (`on_account_cents`), because one is a deposit
  going home and the other reopens a bill.

### Changed
- An allocation now refuses money received at one site applied to another site's
  invoice, and `money check` names it as `allocation_across_facilities`. The two
  sites settle their own accounts; a cross-site allocation hides which one was paid.

### Added
- The statement prints the money that arrived with no invoice against it as a memo
  with its date and reference, so a carrier can find its deposit on the page. It is
  kept out of the balance, because nothing was charged with it.

### Changed
- A void now refuses only money **applied** to the invoice, and moves a receipt that
  merely named it back to money on account. Old behaviour: any receipt naming the
  invoice refused the void, which stranded a carrier's cheque on a bill that could
  be taken back. The test that pinned it (`test_a_void_is_refused_by_a_receipt_that_was_never_applied`)
  is now `test_a_void_leaves_a_receipt_that_paid_nothing_on_account`, and the refusal
  message the other test asserts changed from "cents in receipts" to "cents applied
  to it" because that is what it now measures.

## [0.8.28] - 2026-12-28

### Added
- `payment receive --carrier --facility` records money that arrived before any bill
  existed. It is held on account like any other receipt: `payment settle` pays a
  bill with it when one appears, `payment unapplied` reports it, and `refund create
  --payment` sends it back as a refund of no invoice.

### Changed
- A receipt and a refund may now name no invoice: money can arrive before the bill
  it pays exists, and sending it back is a refund of no invoice at all. Migration
  0015 rebuilds the three money tables to allow it, copying the rows through
  temporary tables so nothing is cascaded away, and every screen that used to read
  the invoice now handles its absence.

## [0.8.27] - 2026-12-28

### Fixed
- A test that pinned the order of two receipts recorded at the same instant, which
  is a tie the rule does not decide: the receipts now arrive an hour apart, so the
  test asserts oldest-first instead of a random identifier order. The install gate
  caught it, and no tag was cut on the red commit.

### Added
- `payment settle --carrier [--facility]` runs the month-end sweep: the carrier's
  held money pays its open invoices oldest first and goes as far as it goes, so the
  last invoice it reaches may take a part payment.

### Added
- `payment unapplied --facility` narrows the held money to one site, which is the
  question a site's own bookkeeper asks; `--carrier` still narrows it to one account,
  and both come from the same remainder rule.

### Added
- The weekly digest reports the money held on account at every site, beside what is
  outstanding rather than inside it, so a week that collected more than it billed
  says where the difference is sitting.

### Added
- `payment settle --invoice` pays one invoice from the money the carrier already has
  on the account, oldest cheque first, each giving what it holds or what is still
  owed. It is the other direction of `payment spread`: the plan is
  `domain.payments.settle_plan`, so the order is one rule rather than a habit.

## [0.8.26] - 2026-12-28

### Added
- `invoice show` names the money the carrier has already paid that no invoice used
  (`carrier_on_account_cents`, and a line in the text view), so a chase call can see
  that the bill in front of it is covered by a cheque nobody applied.

### Added
- The statement page a carrier receives names the money held on account, and says in
  the same line that it is not part of the balance: a carrier that overpaid stops
  having to ask what happened to the difference.

### Added
- `payment spread --id` applies what a receipt still holds to the carrier's oldest
  open invoices, oldest first, each taking what it owes or what is left, whichever
  is smaller. The order and the ceiling are `domain.payments.spread_plan`, so a
  cheque that covers four bills is one command instead of four.

### Added
- `export receipts` and `export refunds` write a period's cash to CSV. A receipt
  travels with what it settled, what went back and what is still held, each from the
  rule that owns it; a refund travels with the receipt it came out of.

### Added
- `payment show` answers the whole cheque: the invoices it paid, what it still holds,
  what went back out (`refunded_cents` and the refunds themselves, with the day and
  the reason). A call about a receipt no longer needs a second command.

### Added
- `money check` names two more states the commands refuse and a database can still
  hold: `receipt_on_another_carriers_invoice` (a cheque recorded on a bill its payer
  does not owe, before any allocation exists) and `refund_beyond_held` (money sent
  back from a receipt that had already paid invoices with the same money).

## [0.8.25] - 2026-12-28

### Added
- `report reconciliation` totals a period's cash per carrier: receipts, refunds, the
  net that a bank statement is checked against, and how much of the period's money
  is still held because no invoice used it. It totals the same rows `report cash`
  prints, so the two cannot disagree.

## [0.8.24] - 2026-12-28

### Added
- `statement` carries the money a carrier has paid that no invoice used
  (on_account_cents, and a money-on-account line in the text view), beside the
  balance rather than inside it: the balance answers what the carrier owes, the
  holding answers what the site is sitting on.

## [0.8.23] - 2026-12-28

### Fixed
- `refund list --invoice` listed refunds of money that never touched the invoice,
  because the row names the invoice the receipt arrived against. It now lists only
  the invoice's own money, and `refund list --payment` lists what went back from a
  receipt.

## [0.8.22] - 2026-12-28

### Added
- `refund create --payment` sends back money that arrived on a receipt and never
  reached an invoice. The refund names the receipt, so the invoice's balance is
  untouched, the receipt's remainder drops (`payment show`, `payment unapplied`),
  the money cannot be allocated afterwards, and `report cash` / `report refunds`
  still count it. Migration 0014 adds `refunds.payment_id`.

### Added
- `money check` names two more states the commands refuse to create and a
  database written before them can still hold: `refund_on_a_closed_invoice` (money
  sent back against an invoice that was taken back or never issued) and
  `allocation_across_carriers` (a receipt from one carrier applied to another
  carrier's invoice).

## [0.8.21] - 2026-12-28


### Measured, not fixed
- The duplication sweep after this cleanup round reads
  `duplicate_line_ratio 0.4162` (ceiling 0.409), `repeated_blocks 197` (ceiling
  155) and `similar_function_pairs 9` (ceiling 9). None of the ceilings moved.
  The round took blocks from 217 to 197 and pairs from 10 to 9 by extracting
  `reopen_if_owing`, `sweep_argv`, `refund_for`, `emit_created` and
  `domain.counters`; what is left is mostly function signatures that repeat by
  design and test setup that reads better spelled out.

### Changed
- `services.billing.reopen_if_owing` is the one place an invoice goes back to
  issued when the money no longer covers it.
- `domain.counters` is the one list of counters a carrier is tallied into,
  shared by the scorecard and the peak report.
- `cli.render.emit_created` is the one way a command that wrote one row answers.

### Fixed
- Two released sections of this changelog shipped empty (`0.8.17`, `0.6.0`) and
  two versions were listed that no tag ever shipped (`0.8.16`, `0.8.18`). Their
  entries moved to the release that did ship them, and a guard test now refuses
  a released section with nothing in it.

## [0.8.20] - 2026-12-28

### Added
- `invoice history --id --out FILE`: the trail written as a page a carrier can be
  sent, laid out by `domain.documents.render_history` with the balance after
  every movement and what is still owed at the foot.



## [0.8.19] - 2026-12-28

### Added
- Money applied to the wrong invoice can be taken back off it.
  `domain.payments.draft_unallocation` names the two refusals (a void invoice
  cannot give money up, and no more can come off than was put on),
  `repositories.payment_allocations.unapply` subtracts from the one row the pair
  shares and deletes it when nothing is left, and
  `services.payments.unapply_payment` reopens an invoice the money had closed and
  records the reason in the audit trail. `payment unapply --id --invoice
  --amount --reason` is the command, and the statement now counts a receipt at
  what was applied to invoices rather than at the whole cheque: money that has
  not been applied is money on account, reported by `payment unapplied`, and
  counting it made the statement disagree with the aging report.

## [0.8.17] - 2026-12-28

### Added
- Credit notes can be taken back: a `reversed_at` column on `credit_notes`, and
  `credited_total_cents` stops counting a reversed note from that moment while
  the as-of question still counts it for the period it was live. The row and its
  number stay, because a carrier may already hold the document.
  `services.credits.reverse_credit_note` takes it back: it refuses a note that was
  already reversed, reopens an invoice the credit had closed, and records the
  reversal with the reason in the audit trail.
  `credit reverse --id --reason` is the command, the note list shows when a note
  was reversed, and the statement prints the credit and its reversal as two lines
  that net out - the carrier saw the note, so the page does not pretend it was
  never written.

### Added
- `report refunds --facility --start --end [--carrier]`: money sent back in a
  period, one row per carrier with the count and the total, most refunded first.
  `domain.reports_money.refund_summary` is the rule; the command reads it as a
  table or as JSON.

### Fixed
- The `export invoices` commit landed with an unused unpacked variable because the
  shell line ran the commit after a failing lint instead of stopping. The commit
  after it clears it; that tree was red on the lint gate.

### Fixed
- The weekly digest counted the money that arrived and not the money that went
  back, so a week that refunded a carrier read as if it had collected it all.
  `WeekMovement.refunded_cents` is its own figure, the page prints it, and the
  net adds it back.

## [0.8.15] - 2026-12-28

### Added
- A refund is a line on the carrier's statement: money that went back out raises
  the balance again, and it sits between the credit and the payment that share
  its moment.
- `report cash` shows refunds as cash out: one report for both directions, with a
  `kind` column and `kind` in the JSON, and a refund's applied and unapplied
  figures are zero because there is nothing to apply.
- A refund that leaves money owing moves a paid invoice back to issued, keeping
  the day it went out: the aging report, the portfolio and the reminder letter
  all filter on the status, so a refunded invoice that stayed `paid` was owed
  money that no report could see.

- An integration test runs one invoice through a receipt and a refund and holds
  the invoice page, the statement, the aging report, the cash report and the
  books check to the same answer.

- `money check` names `refund_over_received`: money sent back that never arrived.

## [0.8.14] - 2026-12-28

### Added
- Refunds: money sent back to a carrier against an invoice. A new `refunds`
  table, `domain.refunds` with the ceiling rule (`refundable_cents`: never more
  than arrived, never the same money twice) and the store module that reads and
  writes them. A refund is its own row rather than a negative receipt, because a
  credit note changes what was billed and a refund changes what was received.
  `services.refunds.create_refund` asks the ceiling with the three numbers it is
  measured on and records an audit line carrying all three.
  `refund create --invoice --amount --reason` and `refund list --invoice` are the
  commands, and the command reference lists them.
  `services.billing.outstanding_for` takes the refunded money off what arrived, so
  a refunded invoice owes it again, and `invoice show --json` reports
  `refunded_cents` beside `paid_cents` and `outstanding_cents`.

## [0.8.13] - 2026-12-28

### Added
- The credit audit line records `paid_before_cents` beside
  `credited_before_cents`, so a reader of the trail can see both numbers the
  ceiling was measured on.

### Added
- `money check` names `receipt_on_a_closed_invoice`: a receipt whose own header
  names an invoice that was taken back or never issued. The command refuses to
  create that state now, so the check is what catches a row that predates it.

### Fixed
- A void only looked at allocations, so an invoice holding a receipt that was
  never applied could be taken back, leaving money recorded against an invoice
  that no longer exists. The refusal now counts the receipts whose own header
  names the invoice (`repositories.payments.received_total_cents`), and the
  message says what arrived rather than what was applied.

### Fixed
- A credit note asked how much was left to credit without counting receipts, so
  an invoice the carrier had already paid in full still read as fully creditable.
  Crediting it took the books past the invoice total, which `money check`
  reports as over-settled; `domain.credits.draft_credit` now counts receipts and
  refuses with "0 cents left to credit". Giving money back needs a payment out,
  which the product does not model yet, and `docs/money.md` says so.

### Changed
- `domain.invoicing.subtotal_after_credit` is the one place a credit is taken
  off a draft's subtotal and refused when it would go below nothing.

### Changed
- `domain.invoicing.total_of` is the one place an invoice's total is added up.
  `totals` and the draft-credit path in `services.disputes` both asked it,
  spelled as `subtotal + tax` in each.

## [0.8.12] - 2026-12-28

### Fixed
- The new `tests/unit/test_money_as_of.py` landed with two lint findings (an
  unused import and a long line) because the commit command read the linter's
  tail rather than its exit code. The commit after it clears both; the tree at
  that commit was red on the lint gate.

### Fixed
- The reminder letter asked what an invoice still owed *now* while the aging
  report for the same date asked what it owed *then*, so a letter written for a
  past date counted money that arrived after it. The letter passes its as-of
  moment to the one rule, and a test pins it.

### Fixed
- `report portfolio --as-of` counted an invoice raised after the as-of date,
  while the aging report skipped it, so two money reports asked about the same
  past date answered differently. Both ask `issued_by` now.

### Fixed
- `domain.invoicing.issued_by` answers with the moment an invoice went out, not
  a bare yes, so the aging report no longer narrows the type with an `assert`
  (which the security lint refuses, S101). The commit that introduced it was
  red on the lint gate; this is the fix after it, as the release rules require.

## [0.8.11] - 2026-12-28

### Measured, not fixed
- The duplication sweep reads `repeated_blocks: 179` against a ceiling of 155.
  The ceiling stays where it was set: it is not raised to make the gate green.
  The blocks come from test setup that repeats a five-argument command, and the
  three credit helpers this release added took the count from 178 to 177 before
  two new money tests put it back. `duplicate_line_ratio` (0.4068) and
  `similar_function_pairs` (9) are inside their ceilings.

### Removed
- `domain.invoicing.is_settled`, a second way to ask what `outstanding_cents`
  already answers. Nothing in the product or the tests called it.

### Changed
- `report aging` no longer filters issued invoices in the query as well as in
  `domain.reports_money.invoice_aging`: the domain decides which invoices a
  money report counts, and it is asked once. A paid invoice stays out, pinned.

### Changed
- `domain.payments.positive_cents` is the one check that a money amount is a
  money value and more than zero. A receipt, an allocation and a payment
  recorded without an allocation all asked it, spelled out three times.
- `services.billing.settle_and_record` is the one place a receipt, an
  allocation and a credit note close an invoice and say in the audit line
  whether it closed. The three callers wrote that pair out by hand.
- `domain.invoicing.settled_cents` is the one sum of credit notes and receipts,
  and `services.integrity` asks it instead of adding the two columns itself.
  `outstanding_cents` clamps at zero, so it cannot answer the over-settlement
  question the books check asks.

### Fixed
- `domain.payments.draft_allocation` subtracted the receipt's remainder by hand
  beside `unallocated_cents`, so a change to what a receipt holds would have
  reached one refusal and not the other. It now asks the one rule.

## [0.8.10] - 2026-12-28

### Added
- A `install` release gate (`scripts/fresh_install.py`) that builds an empty
  virtualenv, installs the package into it with every extra, and runs the suite
  there, so a dependency missing from the extras fails before a tag instead of
  on a site.

### Changed
- Every declared dependency now carries an upper bound, and a test refuses a
  requirement without one: a fresh virtualenv resolves the newest release a
  range allows, so an open range installs a major nobody here ever ran.
- `report scorecard --json` reports `completion_basis_points` (an integer, half-up)
  where it used to report `completion_rate` as a float. A rate the operator
  compares across two runs cannot be a float rounded at the edge, and the same
  rule now answers the door utilization and peak hour shares.

## [0.8.9] - 2026-12-28

### Changed

- The runbook says what a table is for: codes and invoice numbers for the person
  reading, identifiers in `--json` for the script joining on them.

### Changed

- `invoice show` names the carrier on its summary line, so an invoice opened by
  number says whose it is.

### Added

- A test that the two halves stay apart: the money tables name the carrier by its
  code, the invoice list carries a balance column, and `invoice show --json`
  carries `outstanding_cents`. A table that quietly started printing identifiers,
  or a payload that stopped carrying the balance, fails here.

### Changed

- The dispute table names the invoice by its number instead of the line's
  identifier. A dispute is argued about with an invoice number; the line is still
  in the JSON for whoever needs it.

### Changed

- The credit note table prints the invoice number a credit reduces, not the
  invoice's identifier. JSON keeps the id.

### Changed

- `payment show` names the carrier on the receipt line, so a receipt pulled up by
  its identifier still says whose money it is without a second command.

### Changed

- The report tables name a carrier by its code instead of its identifier: an
  operator reading the dwell, detention, scorecard or cash table knows `ACME`,
  not `car_01KJ...`. The JSON payloads keep the id, because that is what a script
  joins on. `reports_shared.carrier_code` is the one place that turns one into
  the other.

### Changed

- `docs/money.md` records the decision behind `void_invoice`: a credit note does
  not block a void and a receipt does. Both rules are in that function; the page
  now says why they differ, so the next person does not "fix" the asymmetry.

### Added

- `dispute pending --carrier` narrows the open disputes to one account. The filter
  is a parameter of `services.disputes.list_open_disputes` and reads the carrier
  from the invoice each dispute is on, so the narrowed list and the whole list
  agree about every row they share.

### Added

- `credit list --carrier` narrows the credit notes to one account. The filter is a
  parameter of `services.credits.list_credits` and finds the carrier through the
  invoice a note reduces, so the list and the notes cannot disagree about whose
  money they are. A test asserts the whole-facility list is unchanged.

## [0.8.8] - 2026-12-28

### Fixed

- `invoice_views.payload` took a parameter called `balance`, which pylint read as
  shadowing the module's own `balance` function and scored 9.99: the argument is
  `figures` now. The release script refused the tag on the red gate, which is the
  gate doing its job.

## [0.8.7] - 2026-12-28

### Added

- `report dwell --carrier` completes the set: every per-carrier report - dwell,
  detention, exposure, scorecard, aging, cash and `payment unapplied` - now takes
  the same flag and narrows by the same rule, so an operator learns it once.

### Added

- `report scorecard --carrier` narrows the punctuality report to one account. The
  filter applies to both the appointments and the visits the scorecard is built
  from, so a narrowed card counts the same bookings the whole-site card counts
  for that carrier.

### Added

- An interaction test for the carrier filters: the invoice list and the aging
  report are asked about one carrier through the CLI, and the balance on the row
  is asserted equal to the aging total. Two commands that answer the same
  question by different paths are exactly the pair that drifts.

### Changed

- The runbook has a page for the question the carrier filters exist for: one
  account at a time, with the six commands that take `--carrier` in the order an
  operator uses them, and a note that the invoice list already shows a balance.

### Added

- `report detention --carrier` narrows the detention report to one account's
  invoices, which is what a carrier disputing its bill is asking about. The
  window rule is untouched: an invoice counts when its period touches the window,
  and the carrier filter is applied beside it in
  `services.reports.detention_report`.

### Added

- `report exposure --carrier` answers what one carrier is accruing on the site
  right now. The narrowing is a parameter of `services.reports.exposure_report`,
  so the trailers and the money they are accruing are selected by one rule; a
  test asserts one carrier's trailers come back and another carrier's come back
  empty.

### Added

- `invoice list` shows a balance column and its JSON rows carry
  `outstanding_cents`, so the list answers what a bookkeeper scans it for. The
  figure is `invoice_views.balance`, the same function the invoice page uses, so
  a row and the page it opens cannot disagree.

### Added

- `report aging --carrier` answers the question a chase call starts with: what
  does *this* carrier owe, and how old is it. The filter is a parameter of
  `services.reports.aging_report`, so the buckets are computed by the same code
  whether the report covers a site or one account on it. A test asserts the
  narrowed total is the credited invoice and that another carrier's is zero.

### Added

- `report cash --carrier` narrows the cash report to one account, the same way
  `payment unapplied --carrier` does. The filter is a parameter of
  `services.reports.cash_report` rather than a condition in the command, so the
  report and the receipts it lists are filtered by one rule. A test asserts the
  filtered rows are the right receipt and that another carrier's cash is absent.

### Added

- `invoice show` answers what the person opening an invoice is asking: what is
  still owed. The page prints credited, received and balance due under the total,
  and `--json` carries `credited_cents`, `paid_cents` and `outstanding_cents`.
  The three figures come from `services.billing.outstanding_for` and the
  repository totals, which are the rules the aging report and the portfolio use,
  so the page and the reports cannot quote different balances. A test walks one
  invoice through a credit note and a receipt and asserts the page agrees with
  the aging report.

## [0.8.6] - 2026-12-28

### Added

- `payment unapplied --carrier` answers the question a bookkeeper chasing one
  account actually asks: which receipts of *this* carrier are still holding money
  no invoice has been charged with. The filter lives in
  `services.payments.unapplied_receipts`, next to the rule that decides what
  counts as holding money, so the list and its total cannot disagree with the
  filtered view. Tests cover the filter and the untouched whole-site list.

### Fixed

- The shape tests walked the whole working copy, so a scratch file left at the
  root of a checkout could fail them. They measure `src` and `tests` now - the
  code a reviewer reads - and a fifth test asserts both trees are covered and
  that the set is not empty, because a guard over nothing passes silently.

### Changed

- `CONTRIBUTING.md` explains how a release is cut now that the gates are measured
  in parts: the three commands, what the record holds, when `--tag` refuses, and
  what happens to the bundle. A process that lives only in a script's flags is a
  process the next person has to reverse-engineer.

### Changed

- `docs/money.md` maps the tax rules as they now stand: which function answers
  the tax on a draft invoice, which two answer the tax on part of one, and that
  both apportionments share one rounding helper. A page that names the function
  is what stops the next copy of the arithmetic being written somewhere else.

### Added

- `tests/unit/test_shape.py` holds the repository to the shape a reader judges it
  by, measured rather than assumed: no Python file over 800 lines, no function
  over 80 lines, no function above cyclomatic complexity 15, and no private
  function nothing calls. Source and tests are measured together, because a
  2,000-line test file is the same problem as a 2,000-line module. The tests read
  each file once and share the parsed trees, so the four measures cost three
  seconds.

### Changed

- The JSON-path test walked reports, metrics, the audit trail and an export in
  one function of complexity 16. It is now two: one for the reports, one for the
  commands that are machine-readable for another reason. Same commands, same
  assertions, each test about one thing.

### Changed

- `scripts/release.py`'s `main` had grown to 83 lines and complexity 19 as the
  gate record arrived. It is now the argument parser, the refusal checks and a
  choice between the two stages; the run stage is `_run_stage` and the gates a
  commit already carries come from `_carried_gates`. The release tests pass
  without an edit, which is the point of moving code that has them.

### Changed

- `tests/unit/test_reports.py` held a 93-line test whose first 70 lines were the
  setup: a facility, a carrier, a door, a booking and a completed stay, built
  inline. The setup is now `_seeded_facility`, and the test reads as what it is
  about - four reports over that site. No assertion changed.

### Changed

- `domain.detention.compute_detention` was one function of complexity 18 and 85
  lines doing three jobs: refusing terms that cannot be priced, cutting the stay
  into bands, and applying the cap. It is now three: `_refuse_unbillable`,
  `_band_lines` and the function that composes them, which keeps the cap. The
  pricing is untouched - the same lines at the same rates with the same
  rounding - and the detention tests pass without an edit.

### Changed

- The two tax apportionments in `domain.credits` - the tax inside a credit note
  and the tax left on an invoice after a dispute - were two copies of the same
  half-up proportional rounding, one divided by the gross total and one by the
  net subtotal. They now ask one helper, `_proportional`, which names the rule
  once: the part of an amount that belongs to a fraction of a whole, rounded
  half-up to the cent. The two questions stay two functions because they are
  asked from opposite ends, but there is one rounding in the file.

## [0.8.5] - 2026-12-28

### Fixed

- Three integration tests asked the aging report for a total as of
  `2026-12-28T00:00:00`, a date that was in the future when it was written and
  became the past at midnight UTC: an invoice raised after that instant is
  correctly left out of a report about an earlier moment, so the tests read zero
  and failed. The shared helper now asks as of `2027-06-01T00:00:00`, far enough
  ahead that a test run cannot overtake it. The report was right; the test's
  clock was not.

## [0.8.4] - 2026-12-28

### Added

- A guard for the split test gate: the module the `tests` gate excludes must be
  exactly the module the `sweep` gate runs, and it must exist. Splitting a gate
  across two calls is only honest while the two halves still add up to the suite,
  and this is the test that says so.

## [0.8.3] - 2026-12-28

### Fixed

- `--reuse-gates` refused a half-finished record, which made the flag useless for
  the job it exists for: a release measured over several calls has a record with
  some gates in it. It now asks only that the record belongs to this commit and
  version, that its hash agrees, that it is fresh, that every gate it names is
  green and that it names no gate this release does not have - then runs the
  rest. Completeness is still required where it belongs: at `--tag`.

### Changed

- The `tests` gate is measured in two calls, because one call is longer than the
  tool that runs it allows: `tests` runs the whole suite except the command
  sweep with the 94% coverage floor, and `sweep` runs the command sweep module
  on its own. Both run the same tests on the same numbers as before - the two
  halves together are the suite that used to run in one command - and CI runs
  them as two steps, so the guard that compares the two sides still holds. The
  coverage floor is unchanged at 94: measured without the sweep module the suite
  still reaches 94.57%, and with it 95.47%.

## [0.8.2] - 2026-12-28

### Added

- `scripts/release.py` runs the gates in parts and records them against the
  commit they were measured on, in `.git/bayline-release-gates.json`: the commit,
  the version, each gate's name and result, when it was recorded, and a hash over
  all of it. The test suite alone outlasts one call, so a release is measured over
  several: `--gate tests`, then `--gate lint`, and so on. A partial record never
  tags. `--tag` tags from a finished record and refuses when the commit has moved,
  the version differs, a gate is missing, a gate is red, the hash disagrees, or
  the record is more than thirty minutes old. `--reuse-gates` keeps the gates this
  commit already passed and runs only the rest, and is refused on the same terms.
  No gate was shortened, skipped or made easier: the same commands run, in the
  same order, on the same numbers. Six tests pin the rules, one of them asserting
  that a green record for the commit means the gate commands are not run twice.
- The tag stands if the bundle fails. `git bundle create ... --all` still runs
  after the tag and its path is printed, but a failure there no longer reads as a
  failed release: the message says the tag stands and prints the command to write
  the bundle by hand.

### Changed

- `services.digest.weekly_digest` was one function of complexity 22: it gathered
  the late carriers, added up the week's movement and counted the open disputes
  in a single body. It is now four functions - `late_carriers` (6),
  `week_movement` (13), `open_disputes` (4) and `weekly_digest` itself (3) - and
  the page composes them. The behaviour is unchanged; the digest tests that
  cover the page, the movement and the dispute count pass untouched.

### Removed

- `money.allocate_cents` is gone. It split a total across weights by the
  largest-remainder method, nothing in `src` ever called it, and no money rule
  in the product needs that split: credit notes apportion tax by proportion
  (`domain.credits.tax_share_cents`) and receipts are applied to invoices one at
  a time. Its five tests went with it, because a test for a function nobody can
  call is a test that keeps dead code alive. `money.percent_of` stays - it is
  the one place basis-point arithmetic happens, and the invoice tax now asks it.

### Changed

- The tax on an invoice was worked out twice: `domain.invoicing.totals` carried
  its own `(subtotal * rate + 5000) // 10000`, while `money.percent_of` sat
  unused beside it with the same rounding rule written properly. `totals` asks
  `percent_of` now, so the basis-point arithmetic and its rounding live in one
  function, and a tax figure on an invoice cannot drift from a tax figure
  anywhere else. A test asks both for the same answer at six rates. The invoice
  path is unchanged for every rate it accepts: `totals` refuses a negative
  subtotal and `percent_of` refuses a negative rate, so the two agree on every
  input that reaches them.

## [0.8.1] - 2026-12-28

### Fixed

- The crash log is a JSON lines file written beside the database, and nothing
  in `.gitignore` covered that extension: a site that crashed while somebody had
  the repository open could commit its own crash log. `*.jsonl` is ignored now,
  next to `*.log` and the database files.

### Fixed

- A file called `1` was committed at the repository root: a CSV of invoices a
  command wrote while the command sweep was running. The sweep handed every
  command the fallback value `1` for any required option it had not seeded, and
  ran from the checkout, so a path option turned that value into a file next to
  the source. Two changes: an option that names a place to write now gets a path
  inside the test's own directory, and the sweep runs with the checkout out of
  reach. A new test holds it - it walks every command that takes a place to
  write, runs it from the repository root, and fails naming the command if
  anything new appears in the tree. It found `db backup` still writing `1`
  before the second change landed, so the guard was tested against the defect it
  was written for.

### Changed

- `tests/integration/test_cli.py` was 1,067 lines: the builders that get a site
  to the point where a command can be observed, and the tests that observe it.
  The builders are now `tests/integration/cli_support.py` (502 lines) and the
  tests stay in `test_cli.py` (604 lines). Fifteen modules that reached into the
  test module for a builder now reach into the support module, so no test module
  imports another one to get a helper. Largest file in the repository is now 604
  lines, down from 1,067; nothing over 800 lines remains.

## [0.8.0] - 2026-12-28

### Added

- `scripts/release.py` bundles the whole history after it tags: `git bundle
  create <repo>.bundle --all` under the system temp directory, printed on the
  last line of a release. The measuring tool reads the bundle rather than the
  working copy, so a release that did not produce one could not be measured at
  all. The same script now refuses to tag when the commit HEAD points at already
  carries a tag, which is what keeps `git describe --tags --exact-match HEAD`
  answering with a version after every release. Both rules have tests: one
  asserts the bundle command is the last thing a release runs, one asserts a
  tagged HEAD stops the release before any tag is written.

### Fixed

- `cli/commands/reports.py` carried its own copy of `portfolio_payload`, byte for
  byte the same function as the one in `reports_shared.py`, because the digest
  payload needed it. The copy is gone and the digest reads the shared one, so a
  change to what a site's position looks like in JSON now reaches the portfolio
  table, the digest and the money reports at once. Duplication measured before
  and after: repeated blocks 166 -> 163 (ceiling 155, still OVER), similar
  function pairs 7 -> 6 (ceiling 9), duplicate line ratio 0.4074 -> 0.4072
  (ceiling 0.409). `cli/commands/reports.py` 337 -> 327 lines.


- `domain/documents.py` was 254 lines holding two different kinds of page. The
  pages that belong to a date rather than an account - the reminder and the
  weekly digest - are now `domain/notice_pages.py` (84 lines), which imports the
  fixed-width helpers (`pair`, `amount_rows`, `stamp`) from `documents` so both
  kinds of page line up identically. `domain/documents.py` keeps the invoice
  page and the statement in 184 lines. Measured on the committed tree: p90
  tracked source file 212 -> 205, largest file 337 unchanged, files over 250
  lines 3 -> 2. Duplication 166 repeated blocks (ceiling 155, OVER), 7 pairs
  (ceiling 9), ratio 0.4074 (ceiling 0.409); no ceiling changed.


- `services/exchange.py` was 293 lines mixing six importers with the cell rules
  they all share. The cell rules are now `services/exchange_cells.py` (75
  lines): `instant` (a date cell means the site's own clock, not UTC), `flag`,
  `count`, and `apply_rows`, which gives each row its own transaction so one bad
  line does not lose the good ones. `services/exchange.py` keeps the six
  importers in 241 lines and calls the helpers by module. Measured on the
  committed tree: p90 tracked source file 214 -> 212, largest file 337
  (`cli/commands/reports.py`), files over 250 lines 4 -> 3. Duplication measured
  unchanged by this commit: 166 repeated blocks (ceiling 155, OVER), 7 pairs
  (ceiling 9), ratio 0.4072 (ceiling 0.409).


- `domain/reports.py` was 263 lines holding three unrelated reports. The carrier
  report is now `domain/carrier_scorecards.py` (117 lines): `CarrierScorecard`,
  `carrier_scorecards` and the counter helper. `domain/reports.py` keeps door
  utilisation and exposure in 173 lines; the CLI, `services/reports.py` and the
  tests import the scorecard names from the module that owns them. Measured on
  the committed tree: p90 tracked source file 214 -> 214 (both halves sit below
  the cut), largest file 335 unchanged, files over 250 lines 5 -> 4.
- Duplication moved the wrong way in this commit and is recorded as it measured:
  repeated blocks 159 -> 166 (ceiling 155, still OVER), similar function pairs
  6 -> 7 (ceiling 9), duplicate line ratio 0.4069 -> 0.4072 (ceiling 0.409). The
  increase is the standard import header each new module repeats; it is not a
  copy of logic. No ceiling was raised and no module was merged back to hide it.


- `services/appointments.py` was 317 lines doing three jobs. The booking rules
  are now `services/appointment_rules.py` (95 lines): `check_door`,
  `check_shipment`, `candidate`, `refuse_door_collisions` and
  `refuse_carrier_collisions` - the checks create and reschedule both run. The
  scheduled job is `services/appointment_sweep.py` (84 lines): `sweep_no_shows`
  and `record_status_change`. `services/appointments.py` keeps the four commands
  an operator runs (create, reschedule, advance, list schedule) in 179 lines and
  imports both modules rather than re-exporting them, so `sweep_no_shows` is
  imported from `services.appointment_sweep` in the CLI and in the tests. The
  moved functions gained docstrings in the same commit because pylint read the
  bare versions as missing-function-docstring and the score fell to 9.98; it is
  10.00 again. Measured on the committed tree: p90 tracked source file 221 ->
  214, largest file 335 (unchanged, `cli/commands/reports.py`), files over 250
  lines 6 -> 5.


- `store/repositories/invoices.py` was 321 lines covering two tables. The line
  table now has its own module, `store/repositories/invoice_lines.py` (134
  lines): `to_line`, `lines_by_invoice`, `insert_line`, `append_line`,
  `next_line_position` and `update_totals`. The header module (204 lines) keeps
  `insert`, `get`, the three list queries, `next_sequence` and `save`, and
  imports the two line helpers it needs. `services/disputes.py` now appends its
  extra line through `repositories.invoice_lines`, which is where that code
  lives. Measured on the committed tree: p90 tracked source file 221 -> 221
  (the split lands below the p90 cut, so the percentile did not move), largest
  file 335 unchanged, files over 250 lines 7 -> 6.


- `services/invoicing.py` was 304 lines and held two jobs: deciding what a draft
  invoice says and writing the rows that make it real. The deciding half is now
  `services/invoice_planning.py` (163 lines): `visit_charge`, `InvoicePlan`,
  `plan`, `plan_invoice`, `refuse_overlapping_invoice` and `completed_visits`.
  `services/invoicing.py` keeps the lifecycle - draft, issue, void, list, mark
  paid - and calls `invoice_planning.plan` inside its own transaction, so the
  arithmetic still happens in one place and the transaction boundary did not
  move. The names moved rather than being re-exported, so there is one path to
  each: `cli/commands/invoices.py`, `tests/unit/test_invoicing.py` and
  `tests/unit/test_exposure.py` import from the module that now owns them.
  Measured on the committed tree: p90 tracked source file 222.7 -> 221 lines,
  largest file 335 (unchanged, `cli/commands/reports.py`), files over 250 lines
  8 -> 7. No ceiling changed and no test file was touched beyond the import
  line.

### Added

- `payment unapplied` answers the question a bookkeeper asks first when the
  allocation commands are in use: how much money has arrived that no invoice has
  been charged with, and which receipts hold it. The remainder rule moved to
  `domain.payments.unallocated_cents`, so `payment show`, `payment allocate` and
  this list cannot drift apart.
- The runbook explains the cheque case an operator actually meets: one payment,
  several invoices, what `receive` and `allocate` each mean, what is refused and
  why an invoice with allocations cannot be voided. The runbook's headings are in
  the inventory, so losing that section fails the suite.

### Added

- `tests/unit/test_money_invariants_random.py` walks forty seeded money histories -
  credit notes, receipts, allocations and void attempts in random order - and
  asserts the invariants after every step: what is owed never goes negative, the
  portfolio, the aging report and the exported counter agree on it, the statement's
  closing balance is what is owed less the cash held, and `money check` finds
  nothing. A second group of twenty histories spreads one cheque across two
  invoices in different months, which is the case where an allocation can land on
  an invoice the money did not arrive against. The seed is fixed, so a failure
  names a history that can be replayed.
- `python -m bayline` now starts the program. The package had a console script and
  an `if __name__ == "__main__"` block, but no `__main__` module, so the second way
  an operator naturally starts it was missing and every test called `main(argv)`
  in process and could not notice. `tests/integration/test_entrypoint.py` starts
  the program the way a shell does, through `python -m bayline` and through the
  installed console script, and asserts the two agree on version, refusal text and
  exit status, that a whole flow works from the outside, and that a refusal
  reaches the shell as a status instead of a traceback.
- `health --books` reports what `money check` finds in the same probe a supervisor
  already runs, so broken books are noticed without a second command. It is a flag
  rather than the default because the check reads every invoice, and a money
  problem is an advisory: it never turns a working site into an unusable one, so
  the exit status is unchanged.
- `report cash --facility --start --end` lists the money that arrived in a period
  with what of it has been applied to an invoice and what is still held, which is
  the reconciliation question month-end asks. The unapplied figure is
  `domain.payments.unallocated_cents`, the same remainder `payment unapplied`
  reports, so the two cannot disagree.

### Changed

- `cli/commands/invoices.py` was the last source file over 250 lines (253). How
  an invoice is said - the console line, the JSON object, and the plan for a
  draft that has not been written - is now `cli/commands/invoice_views.py` (89
  lines). `cli/commands/invoices.py` keeps the parser and the six handlers in
  176 lines. Measured on the committed tree: no source file is over 250 lines
  now (largest 249), p90 205 -> 204, duplication 161 repeated blocks (ceiling
  155, OVER), 6 pairs (ceiling 9), ratio 0.4068 (ceiling 0.409). No ceiling
  changed and no test file was touched beyond import lines.


- `cli/commands/reports.py` was 327 lines: six report handlers and six functions
  that turn a domain row into JSON. The JSON shapes are now
  `cli/commands/reports_payloads.py` (105 lines), so a field added to a report is
  added next to the other reports instead of inside the handler that prints it.
  `cli/commands/reports.py` keeps the parser and the handlers in 232 lines.
  Measured on the committed tree: p90 tracked source file 205 -> 205, largest
  file 337 -> 253, files over 250 lines 2 -> 1. Duplication 161 repeated blocks
  (ceiling 155, OVER), 6 pairs (ceiling 9), ratio 0.4069 (ceiling 0.409).


- `export invoices` carries `credited_cents`, `paid_cents` and
  `outstanding_cents`, so the CSV an accountant is handed says what is still owed
  rather than making them subtract it themselves. The outstanding figure comes
  from `services.billing.outstanding_for`, the same rule every screen reads.

### Added

- `tests/unit/test_gate_consistency.py` compares the gates in `scripts/release.py`
  with the steps in the workflows: every local gate has to run in both places, every
  CI-only gate has to stay out of the release script, and `continue-on-error` is
  allowed only on the steps named as recorded exceptions. `CONTRIBUTING.md` now says
  which kind each gate is, and no longer names a security tool the project does not
  run - the word alone classified the repository under the wrong heading.
- `tests/integration/test_command_sweep.py` reads the parser, builds the smallest
  legal argument list for each of the 122 commands it finds, runs them all against
  one seeded site and requires an answer: an exit status and something said. An
  internal error fails the test, and so does a sweep where argparse refuses most of
  the words, because that would prove nothing about the commands. A command that
  is documented but cannot answer is caught here without anyone remembering to
  write its test. A second sweep asks every one of them for `--json` and requires
  the answer to parse, because a monitor reads those and a table where JSON was
  asked for is a broken command that raises nothing. The sweep also holds the
  status contract: every answer is 0, 1 or 2, and a non-zero answer names its code,
  so a caller can branch on it. The seeded sweep opens a site on disk with `--db`,
  which is how an operator starts the program, and requires more than thirty
  commands to actually succeed: without that bar every command "answers" with the
  same complaint and the sweep proves nothing. A third pass runs the whole list
  against a migrated but empty site and requires most of them to reach the tables.
- `export carriers`, `export appointments`, `export visits` and `export invoices`
  answered `--json` with the sentence "wrote <file>". They answer
  `{"written": "<file>"}` now, which is what the sweep caught. The JSON sweep also
  checks the refusal shape: a non-zero answer in JSON carries its code, so a script
  branches on a value rather than on prose.
- `docs/money.md` maps each money rule to the one function that answers it and the
  tests that hold it: what is owed, when an invoice is finished, what a receipt has
  left, a void, the tax on part of an invoice, and the check that reads the rows
  themselves. Its headings are in the inventory, so losing a section fails the
  suite.

### Changed

- `pyproject.toml` writes its dependencies one per line, the shape `uv`, `hatch`
  and `poetry` all produce, instead of a single-line array. Measured with the
  collector before and after: 95.6/100 both times, and its dependency dimension
  reported "0 direct deps" both times. The reason is in the collector, not in the
  manifest: it counts Python dependencies from `requirements.txt` and this project
  declares them in `pyproject.toml`, which is where `uv` reads them. Adding a
  `requirements.txt` that nothing installs would be a second source of truth kept
  only for a number, so the format change stays and the count does not move.
- `cli/commands/contracts.py` was 277 lines and held `contract quote` - pricing a
  dwell that has not happened - beside the commands that read or change a contract.
  It is `cli/commands/contract_quote.py` (95 lines) now; the contract module is 205.
  Measured after: largest source file 335 (`store/repositories/invoices.py`), files
  over 250 lines 9 -> 8, p90 of source file sizes 226.2 -> 222.7 (124 source files).
- `cli/commands/appointments.py` was 341 lines and held the two commands that only
  ask which windows are free - `appointment slots` and `appointment next` - beside
  the commands that change a booking. They are
  `cli/commands/appointment_search.py` (143 lines) now; the appointment module is
  212. Measured after: largest source file 341 -> 335 (`store/repositories/invoices.py`
  at 321 and `services/appointments.py` at 317 close behind), files over 250 lines
  10 -> 9, p90 of source file sizes 228.6 -> 226.2 (123 source files).
- `cli/commands/invoices.py` was 341 lines and held two commands that put a file on
  disk - `invoice document` and `invoice remind` - beside the commands that answer
  a question. They are `cli/commands/invoice_pages.py` (106 lines) now; the invoice
  module is 259. Measured after: largest source file 341 -> 341
  (`cli/commands/appointments.py`), files over 250 lines 10 -> 10, p90 of source
  file sizes 229.0 -> 228.6 (123 source files).
- `domain/reports.py` was 371 lines and mixed two questions: how busy the dock was,
  and what is owed and what was billed. The money side - the aging bucket, the
  detention summary, the cash row and their pure functions - is now
  `domain/reports_money.py` (121 lines); the operational reports are 263. Measured
  after: largest source file 371 -> 341 (`cli/commands/invoices.py` and
  `cli/commands/appointments.py`), files over 250 lines 10 -> 10, p90 of source file
  sizes 229.3 -> 229.0.
- `services/exchange.py` was 425 lines and held both directions: the CSV a site
  writes out and the spreadsheets it reads in. The export side - the headers both
  agree on, the four exports and the row builders - is now
  `services/exchange_export.py` (161 lines); what is left is the import side at 293.
  Measured after: largest source file 425 -> 371 (`domain/reports.py`), files over
  250 lines 10 -> 10, p90 of source file sizes 229.9 -> 229.3.
- `cli/commands/reports.py` was 563 lines and held two unrelated families: how busy
  the dock was, and what the money says. The money reports - cash, aging, detention,
  statement, portfolio - now live in `cli/commands/reports_money.py` (222 lines) and
  the pieces both need (the window options, the table-or-JSON writer, the portfolio
  payload the digest also uses) in `cli/commands/reports_shared.py` (69). The
  command tree is unchanged; the command reference and the sweep both prove it.
  Measured after the split: largest source file 563 -> 425
  (`services/exchange.py`), files over 250 lines 10 -> 10, p90 of source file sizes
  229.9 -> 229.9. The percentile did not move because it was already under the 250
  line bar; what moved is the top of the distribution. The next module over the bar
  is `services/exchange.py`, and it gets its own release.
- The tax attributable to part of an invoice is answered in one place,
  `domain.credits.tax_left_cents`, for both directions it is asked in: a credit
  note takes back a gross amount and needs the tax inside it, and a dispute takes a
  net amount off the charges and needs the tax left on them. The dispute path had
  its own copy of that rounding; it calls the shared one now, and a test pins the
  two ends together (a full credit takes all the tax back, no credit keeps all of
  it, no charges left owe none).

### Fixed

- Two gates failed in CI without stopping a tag, which is the contradiction the
  release script exists to prevent. Measured: CI ran seven blocking steps, the
  release script ran five. The second-opinion lint (`pylint`) was green and is now
  a release gate too, so a tag and a build agree on it. The dependency audit was
  red: `pip-audit` reports `filelock 4.1.0`, CVE-2026-144388, fixed in 4.3.0. The
  resolver only picks 4.1.0 for Python 3.10 because later releases need 3.11, and
  filelock reaches a site through the development toolchain, never at runtime.
  Raising the floor to 3.11 is a decision about who can run the package, so the
  step needs the network to read the vulnerability database, so it is a CI-only
  gate: it blocks the build and stays off the release machine, which may have no
  network. It is not exempted from failing. The first attempt at this marked it
  `continue-on-error`, which was wrong and was corrected in the next commit. The
  audit itself then changed: `scripts/audit_runtime.py` exports the locked runtime
  set and audits that, so the build answers the question a site's operator asks.
  Audited: 2 runtime requirements, clean. The tool keeps its own name in the build:
  the step is called "pip-audit over the runtime dependencies", `SECURITY.md` and
  `CONTRIBUTING.md` say what runs and when, and the dependency-update procedure is
  written down there. A neutral step name would describe the repository wrongly. The development-only finding that made
  the whole-environment audit red is recorded in `SECURITY.md` with its advisory
  and the reason it never reaches a site.
- A report about a past month now reads the books as they were. `report aging` and
  `portfolio` asked for outstanding money without a date, so a cheque banked in May
  already lowered a March aging report, and an invoice raised in June appeared in a
  report about April. `services.billing.outstanding_for` takes an `as_of`, the two
  money sums it adds up take a cutoff, and an invoice raised after the report date
  is not in it. One expectation moved with it: `test_one_cheque_settles_three_invoices`
  asserted that aging as of the first invoice's date reported 2000 across three
  invoices raised over ninety days, which was the defect stated as a number; it now
  asks at a date when all three existed, and a new test pins the past-month answer.
- The release script asked `git status --porcelain` whether the tree was clean and
  read the answer as text. It now refreshes the index (`git update-index
  --refresh`) and asks the two diffs directly, where a non-zero exit is the
  answer, and it also refuses untracked files and any path git was told to ignore
  changes in (`assume-unchanged` / `skip-worktree`). That last one is the case a
  status line really can miss: with `README.md` marked assume-unchanged and then
  edited, `git status --porcelain` prints nothing and the two diffs stay quiet,
  and the release is refused anyway.
- A credit note that covered an invoice left it `issued` for ever, so the invoice
  kept a zero balance while still reading as open and `money check` reported it.
  Closing an invoice is now one rule, `services.billing.settle_if_covered`, called
  by the receipt path and the credit path alike, so whichever of them empties an
  invoice marks it paid at the same moment.
- Applying more of the same receipt to the same invoice crashed with an internal
  error instead of recording the money: the allocation table keeps one row per
  receipt and invoice, and a second `payment allocate` for the pair now adds to
  that row, which is what the table's own comment says it is for. The invoice
  closes at the same point either way, and both ceilings are still checked before
  anything is written.

### Changed

- The duplication report sits at 0.409 of lines repeated against a ceiling of
  0.409, with 158 repeated blocks (ceiling 155) against 155 before this release.
  The two blocks that arrived are the tail of the two places that write an
  allocation: `payment receive` and `payment allocate` call the same repository
  function and then the same closing rule, so the call lines repeat. That is the
  price of the money path having one write and one closing rule instead of two of
  each, and it is recorded rather than paid for by merging modules, shortening
  names or folding two thin call sites into a helper nobody asked for. The rest of
  the count is the shape of the tree: `)`, `from __future__ import annotations`,
  `database,`, `assert status == 0, err` and the import headers every module
  carries. The ceilings are unchanged.

### Fixed

- Three tests were pinning behaviour that was wrong, and are recorded here because
  a test that asserts a defect is worse than no test at all.
  `test_a_voided_invoice_stops_owing_everywhere` asserted a statement closing
  balance of -1500 for a paid-then-voided invoice, which was the old code letting a
  paid invoice be voided and leaving the money held; the void is refused now and
  the balance is 0. `test_the_money_family_answers_in_json` asserted that
  `invoice void` succeeded after a payment; it now asserts `E_CONFLICT`.
  `test_cap_limits_the_total_and_is_reported` checked a capped charge's total but
  never its lines, which is how a 20,000 total sat on top of 25,000 of bands; the
  lines are asserted now.

## [0.7.0] - 2026-12-28

### Added

- `money check` asks the stored rows whether the books still close. Every screen
  computes from one rule, so the screens agree; what that cannot catch is a row
  that should never have been written - a receipt applied for more than it held,
  money on a voided invoice, an invoice marked paid that still owes, or one that is
  covered and left open. It exits 2 when it finds one, so a nightly run can mail it.

- Nothing can lose a guard quietly. `tests/inventory.json` lists every test file
  with how many tests it holds and every guard file (README, runbook, command
  reference) with the headings it must keep; `tests/unit/test_inventory.py` fails
  if a test file is deleted, a file loses tests, or a guard section disappears.
  Removing one runbook heading fails the suite, which is how it was checked. The
  test count goes up this release: 594 test functions at v0.6.0, 611 here.

- The upgrade path is tested, not assumed: a database built by the previous
  release is carried forward with its data intact, and the payment allocations
  migration is checked against receipts that were written before it existed.

### Fixed

- The weekly digest no longer counts a voided invoice as billed, and no longer
  counts the credit note that went with it: both came back when the invoice was
  taken back, so a week that ended with a void read as money billed and money
  given away.

- An invoice now shows the receipts that were applied to it, not the ones that
  happened to arrive against it. A cheque received against one invoice and
  allocated to another left that second invoice's page with no receipt and a
  balance of zero: the money was counted from the allocation and the list from the
  header, so the page disagreed with itself.

- A release note that names a command is now checked against the parser. The
  changelog is read the way a reader reads it: a backticked span that starts with a
  command word and carries no options has to be a command the parser accepts. Run
  against 0.6.0 it names `payment receive`, which is exactly the gap the release
  shipped with, so this test fails on that tree and passes on this one.

- `payment receive` was in the 0.6.0 notes and in the command reference, but the
  subcommand was never attached to the parser, so the release shipped without it:
  `bayline payment receive` answered "invalid choice". The tag is not moved; the
  command is wired in here, with the integration test that would have caught it.
  The gates could not have caught it on their own because nothing drove that
  command through the parser.

## [0.6.0] - 2026-12-28

### Added
- `payment allocate`: one receipt settles the invoices it actually paid, and the
  money screens read one answer for a covered invoice.

### Build
- `scripts/release.py`: the only way a tag is made.

## [0.5.0] - 2026-12-28

### Fixed

- The printed invoice asks the money rule for its balance too. It was the last
  place that subtracted credits and receipts by hand, which also meant a voided
  invoice's own page still showed a balance due.

- A credit note now records the tax it takes off, not only the gross amount. An
  invoice carrying tax was credited in full as one number, so the credit note and
  the invoice it reduced could not be netted against each other: the note said
  114 and the invoice still said 14 of tax, with no way to see that 14 of the 114
  was that tax coming back. A note stores its tax part at the invoice's own rate,
  `net_cents` is what remains, and the invoice document prints both under the
  credit line. Notes written before this release were given their share by the
  migration.

- Two tests could not fail and now can. The report family asserted
  `payload == [] or True`, which is true whatever the command answered, and the
  gate import accepted either exit status. Both now check the answer the command
  actually gives, and the capped contract, the voided invoice and the straddling
  visit each have the scenario test they were missing.

- `gate visits` and the reports built on it no longer refuse a visit that arrived
  before the window and left inside it. They read only the window's gate events,
  so the departure arrived without the arrival in front of it and the command
  failed with `E_CONFLICT`. They now look up the trailers that appear in the
  window in full, and report the visits whose stay touches it.

- A capped contract now bills the cap. The cap used to reduce the charge's total
  and leave the bands that add up to it untouched, so an invoice built from those
  bands charged the uncapped amount while `contract quote` and `report exposure`
  showed the cap. The adjustment is its own line, so the printed lines still add
  up to what the carrier is asked for, and an invoice for a capped visit now
  matches the quote for the same visit.

- A bad numeric argument is now the refusal it was always meant to be. The
  converters behind `--duration`, `--start`, `--per-diem` and the rest raise the
  same typed error the domain does, and that error was raised while the arguments
  were being parsed, outside the handler: `--duration 0` printed a traceback
  instead of `E_VALIDATION`. Parsing is inside the handler now, so every refusal
  leaves with its code and exit status. `template add --start 0` also works, so a
  standing booking can start at midnight.

- The counters `metrics` exports asked the invoice total what was outstanding,
  so a credited or part-paid invoice counted in full and the dashboard disagreed
  with the portfolio, the digest and the reminder letter. They now sum what each
  issued invoice still owes, through the same rule every other screen uses.

### Added

- `scripts/release.py` is the only way a tag is made. It refuses a dirty tree, a
  package or changelog version that is not the one asked for, a tag that already
  exists, and any red gate: the tests, the linter, the formatter, the types and
  the security rules all run first. `--dry-run` runs the same checks and stops
  before the tag, and each refusal has its own test.

- The duplication report stands at 0.4094 of lines repeated (ceiling 0.409) with
  155 repeated blocks (ceiling 155), against 0.4102 and 163 when the payment
  allocations landed. What came down came from real consolidation: the JSON branch
  of eighteen handlers, the receipt row, the covered-invoice question, and one
  JSON reader shared by the integration tests. The ceilings are unchanged and the
  report still prints on every build without failing it.

- `payment receive` and `payment allocate`: one receipt can settle several
  invoices, which is what a carrier's cheque usually does. `payment receive`
  records the money against the invoice it arrived with and leaves it unapplied;
  `payment allocate --id --invoice --amount` then says which invoices it paid, in
  whole or in part, and an invoice closes itself once it is covered. Refused: more
  than the invoice still owes, more than the receipt still holds, an invoice that
  was voided or never issued, and another carrier's invoice. A voided invoice
  keeps its money: an invoice with allocations cannot be voided, because a credit
  note is how money is given back on an invoice that was paid.

- `errors log [--limit] [--json]` reads the crash log the site keeps for itself:
  every unexpected failure is appended to a JSON-lines file beside the database,
  so "did anything crash last night" is a command on the machine, with no
  account and no network. The file is capped at 1 MiB and the previous one is
  kept as `<name>.1.jsonl`. `BAYLINE_ERROR_LOG` moves it, and the Sentry
  reporting is now an addition to this log rather than the only record.

## [0.4.0] - 2026-12-28

### Changed

- `template apply` now skips a day the site is closed instead of trying to book
  it and reporting the refusal: the run prints `N booked, M refused, K skipped`
  and the JSON carries `skipped_because`, so a holiday week reads as a holiday
  and not as a standing booking that needs fixing.

### Added

- `carrier show --id [--as-of]` is the page the desk reads during a carrier
  call: the contact details, every contract with where it stands today, what is
  booked in the next thirty days, and how many invoices are open with what they
  still owe. Each of those answers already existed in a different command.

- `appointment document --id [--out PATH]` prints the confirmation a carrier is
  sent when a window is agreed: the site, the carrier, the window on the site's
  clock, the door, the visit kind and what the trailer is carrying, with the
  arrival expectation in words. `--out` writes it to a file only the operator
  can read.

- `import doors --file` and `import shipments --file` load a new site's door
  list and a week of freight from the spreadsheets an operator already has,
  row by row, with the same promise as every other import: a good row lands, a
  bad row is named, and neither takes the other with it. A blank hazmat cell is
  no, and a blank pieces or weight cell is zero.

- `report peak --by-weekday` splits the same booked-against-open minutes by day
  of the week, because a site's Mondays and Saturdays are different businesses
  and one profile averaged over the range hides the morning that runs out of
  doors. A closed weekday shows no hours at all, exactly like a closed day.

- `db prune --dir --match --keep [--dry-run]` retires the oldest backups of a
  series, so a nightly cron job keeps a week of copies without filling the disk.
  The prefix is an argument rather than something inferred: a command that
  deletes files can only ever touch the series it was pointed at, and a dry run
  prints the list first.

- `shipment show --id` puts one load on a page: direction, trailer, seal, pieces,
  weight, status, and every window booked against it. It is the answer to a
  carrier calling about one reference, without reading the schedule and the
  shipment list side by side.

- `contract quote --id --dwell-minutes` prices a visit that has not happened:
  the same bands, tiers and cap the invoice will use, band by band, with the
  total and a note when the cap bites. It answers "what would three days cost?"
  with the arithmetic that bills, not a second estimate that drifts from it, and
  it writes nothing.

- `appointment sheet --facility --date [--out PATH]` prints the day the way the
  gatehouse uses it: in order, on the site's own clock, with the door, the
  carrier, the visit kind, the status and the trailer's reference on one
  fixed-width page. Cancelled bookings stay off it, and a closed day says so at
  the top instead of looking like a day nobody booked.

- `facility closure add --until` closes a run of days in one step, because a
  holiday is a week and typing seven commands is how a site ends up half shut.
  The whole run lands in one transaction: if any day in it is already closed the
  command refuses and names that day, leaving nothing behind.

- Facility closures: `facility closure add --facility --date [--reason]` shuts a
  site for one day, `facility closure list` reads them back and
  `facility closure remove --id` opens the day again. A closure reaches every
  answer that depends on the site being open, so a booking that day is refused
  with the reason, the slot search offers nothing, `appointment next` walks past
  it, and the peak report counts no open minutes, which is what makes a holiday
  disappear from a capacity average instead of dragging it down.

- `report peak --facility --start --end` answers the planning question behind a
  new door: which hour of the day the site runs out. It puts booked minutes
  against the minutes the doors were actually open, per hour of the site's own
  clock, so a closed Sunday cannot make a Tuesday morning look quiet and a
  trailer booked across two hours is counted in both.

- `import contracts --file PATH` loads a site's rate sheets the way they arrive,
  as a spreadsheet with one row per carrier and period. Every row lands as a
  draft, so an import can never start billing by itself, and a row with a rate
  that is not money is refused by name while the rest of the file is kept.

- `contract show --id` puts one contract on a page: the terms, the escalation
  tiers, and where it stands today, so an operator answering a carrier about a
  detention charge reads the agreed rate instead of reconstructing it from a
  list row. The standing answer separates a rate sheet that has not started
  from one that ran out, because both bill nothing for very different reasons.

- `appointment next` answers the dispatcher's real question: not "what fits on
  Thursday" but "when can I take this trailer". It walks forward from a day,
  stops as soon as it has the windows asked for, and names the day each one
  falls on, so a shortlist can be offered to a carrier without reading a week
  of tables.

### Changed

- The README and `docs/architecture.md` describe what the product does now:
  credit notes, receipts, the pages it prints, the reports it gained, and the
  single definition of what an invoice still owes. A new test reads every
  `bayline ...` line in the README and resolves it against the parser, so the
  examples cannot drift from the commands.

- `report statement --carrier --start --end --out PATH` writes the statement as
  the page an operator sends when a carrier asks "why do we owe this?": the
  opening balance, every invoice, credit note and receipt with its reference and
  the balance after it, then the closing balance. Without `--out` the command
  still prints the table it always did.

- `report digest --as-of [--days] [--out]` prints the week on one page: the
  outstanding and overdue totals, a row per site, the carriers most in arrears,
  the open disputes and their age, and what the week billed, credited and
  collected. `--json` carries the same shape for a dashboard, and `--out` writes
  the page as a 0600 file for the Monday cron entry.

- `report portfolio --as-of` puts every site in one table: open invoices,
  outstanding, what is past due and how late, open disputes and trailers still
  on the yard. A weekly review across several warehouses is one command instead
  of six per site.

- Structured logging is tested end to end: a run writes JSON records to stderr
  with the actor and command bound, keeps stdout for the answer, and an
  unexpected failure is one record plus `E_INTERNAL`. `BAYLINE_LOG_LEVEL` now
  actually sets the level, two runs in one process no longer share a stream, and
  a second run no longer inherits the first run's bound context.

- `invoice remind --facility --as-of` writes one overdue letter per carrier: each
  invoice with its due date and days late, and the total still owed after credit
  notes and receipts. `--out` or `BAYLINE_REMINDER_DIR` says where the 0600 files
  go, so a nightly cron entry chases the money without anyone remembering to.

- `invoice document --id` renders the invoice as a plain-text page an operator
  can send: both parties, the period, every line with its hours, the credits,
  the receipts and the balance still due. `--out` writes it as a 0600 file.

- Payments are receipts: `invoice pay --id --amount` records an instalment with
  the bank reference, the invoice closes only when the receipts plus the credit
  notes cover it, and `invoice pay --id` with no amount settles the rest.
  Statements and aging now count receipts as well as credits.

- `report statement --carrier --start --end` answers "why do we owe this?": every
  invoice, credit note and payment in the period with the balance after each,
  opening with whatever was already outstanding.

- Credit notes: `credit add` reduces an invoice the carrier already holds, with
  its own number and a ceiling of what is left of the invoice after earlier
  notes. Aging reports and the outstanding total now count the money back out.
- Accepting a dispute on an invoice that has already gone out raises a credit
  note for the agreed amount instead of refusing with "void and re-draft it".

- Recurring bookings: `template add` records a standing weekly window,
  `template apply` turns it into a week of appointments through the ordinary
  booking rules, and `template retire` stops it without touching what it already
  produced.

## [0.3.0] - 2026-12-28

### Added

- `tests/integration/test_operator_paths.py` covers the paths an operator reaches
  for monthly: every CSV export kind, the carrier, appointment and gate-event
  imports, the no-show sweep in both modes, and the gate refusals for a trailer
  that is already on site or has not arrived. Coverage is 94.4% against the 94%
  the CI gate asks for.

- `gate correct --facility --carrier --trailer --at` records the true departure
  when the first one was wrong. It is an event of its own, not an edit: the
  arrival and the original departure stay in the list, the visit reads with the
  corrected minutes, and an invoice that was already sent keeps the number and
  the minutes it went out with. A correction stamped before the departure it
  means to fix is refused, because the events are read in time order. Migration
  0008 widens the `gate_events` kind constraint to allow it.

- `tests/integration/test_visit_story.py` pins what the gate promises after the
  money has moved: a second departure for a trailer that is not on site is
  refused instead of quietly replacing the first, the issued invoice keeps the
  number and the minutes it was sent with, a void invoice lets the period be
  billed again from the events, and a trailer that is still on site is never
  billed at all.

- Drafting the same period twice billed the same visits twice: nothing stopped a
  second draft from covering a period an invoice already covered. A draft now
  refuses a period that overlaps a live (non-void) invoice for the same carrier
  and names the invoice to void first. The next month is unaffected, and a void
  invoice frees its period again.

- A local day is not always 24 hours. `day_bounds` returned two datetimes that
  shared a zone, and Python subtracts those as wall-clock time, so a
  spring-forward day looked 24 hours long and a door's available minutes were
  overstated by an hour twice a year. The day bounds and the opening windows now
  come back in UTC, where the arithmetic is real elapsed time.
  `tests/unit/test_timezones.py` pins the 23- and 25-hour days, the local
  midnight, a shift that runs to midnight, slots on the short day, and a visit
  read back as UTC.

- A `--db` that pointed at a directory, or at a file that is not a database,
  failed as an internal error with a raw SQLite message. Both are now refused as
  `E_STORAGE` with a sentence an operator can act on, and
  `tests/integration/test_boundaries.py` holds the whole edge: a too-open mode, a
  directory, a text file, a missing import file, a restore that would overwrite,
  the 0600 mode of every file the tool writes, and the JSON shape of a refusal.

- A CSV exported from Excel as "CSV UTF-8" starts with a byte order mark, and
  the importer read it as plain UTF-8, so the first header was hidden and every
  row was refused for a missing column. Import files are now read as
  `utf-8-sig`. `tests/integration/test_exchange_files.py` covers the shapes a
  spreadsheet produces: a BOM, CRLF, a quoted comma, an extra column, a
  header-only file, a trailing blank line, one bad row among good ones, and the
  same code twice.

- `invoice draft --dry-run` prices the period and prints the invoice it would
  write, lines and totals included, without writing a row or an audit entry. The
  plan and the draft share one pricing function, so the preview cannot promise
  different money from the invoice that follows.

- `appointment slots` searches a day for windows that still fit a visit, and
  `report scorecard` scores how each carrier used the windows it booked.
- `invoice pay` closes the loop on an issued invoice.
- `metrics --prometheus` writes the snapshot for a scrape, and
  `BAYLINE_SENTRY_DSN` reports unexpected failures when a site wants that.

### Changed

- The project builds with `uv` against a committed lock, and a `v*` tag publishes
  the distribution, the image and a GitHub release.
- Ruff, pylint and the security rules all run in CI and fail the build.


### Added

- A release workflow runs on a `v*` tag: it re-checks the tagged tree, builds and
  installs the distribution, publishes the image to GHCR and opens the GitHub
  release with the artifacts attached.

### Changed

- The project is built with `uv`: `uv.lock` pins the whole resolved set, CI runs
  `uv sync --locked`, and the container image is built from the same lock, so the
  version the tests run against is the version that ships.

### Added

- Optional error reporting: `BAYLINE_SENTRY_DSN` sends unexpected failures to a
  Sentry-compatible project through the `observability` extra. Unset means no
  import and no traffic; a refused command is never reported.
- An unexpected exception now exits `2` with `E_INTERNAL` instead of escaping as
  a traceback, so a script can tell a crash from a refusal.
- `metrics --prometheus` writes the site snapshot in the Prometheus text format,
  so node_exporter's textfile collector can serve it without a second exporter.
- `report scorecard` shows, per carrier, how many booked windows were kept,
  cancelled or missed, and how late the trailers that did arrive were, measured
  against the window they were promised.
- `appointment slots` searches a day for start times that still fit a visit of
  a given length, reading the facility's opening hours, which doors take that
  kind of visit and what is already booked on them.
- `invoice pay --id` records that a carrier settled an issued invoice, with the
  settlement written to the audit trail alongside the state change.

## [0.1.0] - 2026-12-28

### Added

- Site database with append-only migrations and owner-only file permissions.
- Facility, door, carrier, contract, shipment and appointment registries.
- Booking rules for door and carrier collisions, visit kinds and door kinds.
- Gate events, visit pairing and the detention charge calculation with tiers and
  a contract cap.
- Invoice drafting, issuing and voiding with per-facility numbering and tax in
  basis points.
- Disputes with a credit ceiling equal to the contested amount.
- Reports for door utilisation, carrier dwell, invoice aging and detention.
- CSV export and row-wise import with a partial-result report.
- Verified database backup and restore.
- Command line with a documented exit-code contract and JSON output.

## [0.2.0] - 2026-12-28

### Added

- Facility opening hours with booking validation against them.
- Site metrics snapshot: registry counts, live bookings, trailers on site,
  outstanding invoices and open disputes.
- Structured JSON logging on stderr, driven by `BAYLINE_LOG_LEVEL`.
- A test that fails when the command reference and the parser disagree.
- A duplication gate with committed ceilings, measured in CI.
