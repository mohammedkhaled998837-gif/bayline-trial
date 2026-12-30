# Command reference

Global options come before the command:

| Option | Meaning |
| --- | --- |
| `--db PATH` | site database (default `$BAYLINE_DB`) |
| `--actor NAME` | who is making the change, recorded in the audit trail (default `$BAYLINE_ACTOR`, else `operator`) |
| `--timezone ZONE` | IANA zone used to read and print wall-clock times (default `$BAYLINE_TIMEZONE`, else the zone of the site the command works on; `UTC` only when the database holds sites in more than one zone and the command names none) |
| `--json` | print JSON instead of a table |
| `--version` | print the version |

## Database

| Command | Effect |
| --- | --- |
| `db init --path PATH` | create the database and apply every migration |
| `db migrate` | apply pending migrations |
| `db status` | show the schema version and pending migrations |
| `db backup --to PATH` | write a consistent copy |
| `db verify --file PATH` | integrity-check a backup and report its schema |
| `db restore --from PATH --to PATH` | restore a verified backup into a new file |
| `db prune --dir DIR --match PREFIX --keep N [--dry-run]` | delete the oldest backups in that series, keeping the newest N |
| `health [--books]` | schema, integrity and writability checks; `--books` adds the money check as an advisory |
| `metrics [--prometheus]` | one snapshot of site counts: doors, bookings, trailers on site, invoices, disputes |
| `audit recent --limit` | the most recent changes across the site |
| `audit entity --type --id` | every change recorded against one record |

## Registry

| Command | Effect |
| --- | --- |
| `facility add --code --name --timezone` | register a site |
| `facility list` / `facility show --id` | read sites |
| `facility update --id --name [--timezone]` | rename or re-zone a site |
| `facility hours show --id` | list the configured opening hours |
| `facility hours set --id --window WEEKDAY=HH:MM-HH:MM` | replace the opening hours; repeat `--window` for a split shift, and hours that would leave a live booking outside them are refused |
| `facility closure add --facility --date [--until] [--reason]` | shut the site for a day or a run of days; bookings then are refused, and so is closing a day that already has live bookings on it |
| `facility closure list --facility [--from] [--to]` | read the closed days |
| `facility closure remove --id` | open a closed day again |
| `door add --facility --code --kind --trailer-limit-ft [--hazmat]` | register a door |
| `door list --facility` / `door close --id` / `door open --id` | manage doors; `close` is refused while live bookings are still on the door or a standing weekly booking points at it |
| `carrier add --code --name [--scac] [--email]` | register a carrier |
| `carrier list` / `carrier update` / `carrier deactivate` / `carrier activate` | manage carriers; `deactivate` is refused while live bookings are still open on the account |
| `carrier show --id [--as-of]` | one carrier's terms, upcoming bookings and balance |
| `carrier limits --id` | every move on one carrier's credit limit, newest first: what the figure was before, what it became, and whether the move raised, lowered, set or removed the ceiling |
| `carrier set-limit --id ID --limit MONEY` | set what the site will have outstanding for one carrier, across every site it is billed at; `0` removes the limit, and `invoice issue` refuses a bill that would pass it |
| `contract add --facility --carrier --code --from [--to] --free-minutes --per-diem --increment-minutes [--max-per-diem] [--tier MINUTES:RATE]` | draft detention terms |
| `contract list --facility [--carrier]` / `contract activate --id` / `contract void --id` | manage contracts; `void` is refused once the terms have priced an issued invoice |
| `contract show --id` | one contract's terms and where it stands today: draft, not yet, in effect or ended |
| `contract quote --id --dwell-minutes` | price a hypothetical visit with the contract's own bands and cap |
| `shipment add --facility --carrier --reference --direction --trailer [--pieces] [--weight-lb]` | register a shipment |
| `shipment list --facility [--status]` / `shipment advance --id --status` | manage shipments |
| `shipment show --id` | one load's freight facts and the bookings made for it |

## Operations

| Command | Effect |
| --- | --- |
| `appointment add --facility --carrier --kind --start --end [--door] [--shipment] [--trailer-length-ft] [--allow-past]` | book a window | `--trailer-length-ft` is checked against the door's own limit.
| `appointment list --facility --start --end` | read the schedule |
| `appointment slots --facility --date --duration [--kind] [--door] [--step] [--as-of] [--merge]` | find windows that still fit a visit |
| `appointment next --facility --from --duration [--count] [--within-days] [--kind] [--door] [--as-of] [--step]` | the soonest windows that fit a visit, searching forward from a day |
| `appointment move --id --start --end [--door]` | reschedule |
| `appointment sweep --facility --as-of [--dry-run]` | mark overdue confirmed bookings as no-shows |
| `appointment document --id [--out PATH]` | one booking as the confirmation a carrier is sent |
| `appointment sheet --facility --date [--out PATH]` | the day's bookings as the page the gate keeps |
| `appointment advance --id --status` | move along the lifecycle |
| `template add --facility --carrier --kind --weekday --start --duration [--door]` | book the same window every week |
| `template list --facility [--status]` / `template retire --id` | read or stop a standing booking |
| `template apply --facility --week-start` | turn the standing bookings into a week of appointments, skipping days the site is closed |
| `gate record --facility --carrier --trailer --kind --at [--appointment]` | record an arrival, yard move or departure |
| `gate correct --facility --carrier --trailer --at` | record the true departure when the first one was wrong |
| `gate events --facility --start --end` / `gate visits --facility --start --end` | read what happened |
| `invoice draft --facility --carrier --start --end [--tax-bps] [--dry-run]` | bill completed visits; `--dry-run` shows the invoice it would write and writes nothing | `--dry-run` also says whether issuing the draft would pass the account's credit limit.
| `invoice list --facility [--carrier] [--status] [--due-before DAY] [--due-after DAY] [--by-carrier] [--by-month] [--months N] [--by-quarter] [--quarters N] [--as-of DAY] [--out PATH] [--export PATH]` | the invoices at a site, as a table, a sheet or CSV, what each carrier was billed with what it still owes, or what was billed in each of the last months or quarters |
| `invoice show --id` | one invoice with its lines, as a table or JSON |
| `invoice history --id [--out] [--export]` | everything that changed what one invoice owes, with the balance after each, as a table, a page or CSV |
| `invoice document --id [--out PATH]` | the invoice as a page to send, with credits, receipts and the balance |
| `invoice remind --facility --as-of [--carrier] [--min-days N] [--out DIR] [--dry-run] [--show] [--ignore-promises]` | one overdue letter per carrier that owes, written to `$BAYLINE_REMINDER_DIR` by default; a bill a carrier promised to pay on a day still ahead is left out of the letter unless `--ignore-promises` is given; `--dry-run` names the letters and writes none, `--show` prints one carrier's letter |
| `invoice promise-break --id PROMISE_ID` | record that the promised day passed without the money, with a reason saying what the carrier did instead |
| `invoice promise-keep --id PROMISE_ID` | record that the carrier paid on the day it promised |
| `invoice promises --id ID` | the days a carrier promised to pay one invoice by, with how each one ended |
| `invoice promise --id ID --amount MONEY --for DAY [--note TEXT]` | record the day a carrier said the money arrives; nothing moves, the invoice keeps what it owes, and the promise is stored against it |
| `invoice write-off-reverse --id WRITE_OFF_ID --reason TEXT` | put a written-off debt back on the books; the row keeps its amount and its reason and every total counts it again |
| `invoice write-off --id ID --amount MONEY --reason TEXT [--written-at WHEN]` | stop carrying part of what an invoice still owes, recording the day and the reason; the balance falls the way a credit makes it fall, and the invoice stays issued |
| `invoice issue --id [--term DAYS] [--apply-held] [--dry-run]` / `invoice pay --id [--amount] [--reference] [--dry-run]` / `invoice void --id [--dry-run]` | change invoice state; a payment can be an instalment, `--apply-held` pays the new bill from the carrier's money on account, `invoice issue --dry-run` says what the bill would be, when it would fall due and whether the credit limit would stop it, and `invoice pay --dry-run` shows what would be recorded and what would be left owing |
| `money check [--code CODE] [--codes] [--summary] [--out PATH]` | report every stored row that breaks a money rule, count the findings per rule, or write them as a sheet; exits non-zero when it finds one |
| `payment remittance --id [--out PATH] [--export PATH]` | one payment as an advice: what it settled, what each invoice still owes, what it held, as a page or CSV |
| `payment remittance --by-carrier --facility --carrier [--after DAY] [--before DAY] [--out PATH] [--export PATH]` | every receipt one carrier sent in a window of arrival days, with the invoices each one settled, as a list, a summary page or CSV |
| `payment receive --invoice --amount [--reference] [--received-at]` | record money that arrived, before saying which invoices it pays; `--received-at` dates it to the day it landed |
| `payment receive --carrier --facility --amount [--reference] [--received-at]` | record money that arrived before any bill existed |
| `payment unapply --id --invoice --amount --reason [--dry-run]` | take part of a receipt back off an invoice; `--dry-run` shows the balance it would return to and whether the invoice reopens |
| `payment allocate --id --invoice --amount [--dry-run]` | apply part of one receipt to one invoice |
| `payment settle --invoice [--dry-run]` | pay one invoice from the money its carrier already holds; `--dry-run` answers with what it would settle and moves nothing |
| `payment settle --carrier [--facility] [--dry-run]` | pay every open invoice the held money can cover, oldest first; `--dry-run` shows the plan and changes nothing |
| `payment spread --id [--dry-run]` | apply a receipt's remainder to the carrier's oldest open invoices; `--dry-run` names them and changes nothing |
| `payment show --id [--out PATH]` | what one receipt has been applied to, what went back and what is left of it, as a table or a page to send |
| `payment history --id [--out PATH] [--export PATH]` | everything that happened to one receipt, with what it held after each step, as a table, a page or CSV |
| `payment unapplied [--carrier] [--facility] [--export PATH]` | every receipt still holding money no invoice has been charged with; the filters narrow it to one account or one site, `--export` writes the rows as CSV |
| `payment unapplied --by-carrier [--carrier] [--facility] [--as-of DAY] [--out PATH] [--export PATH]` | the held money rolled up per carrier: how much, how many receipts and how long the oldest has sat, as a table, a page or CSV |
| `payment unapplied --by-month [--carrier] [--facility] [--as-of DAY] [--out PATH] [--export PATH]` | the same held money cut by the month it arrived, with how long the oldest in each month has sat, as a table, a page or CSV |
| `credit add --invoice --amount --reason [--raised-at DAY] [--dry-run]` | reduce an issued invoice by a credit note, dated the day it was agreed; `--dry-run` shows the credit, its tax part and what the invoice would still owe |
| `credit reverse --id --reason [--reversed-at DAY] [--dry-run]` | take back a credit note raised in error, dated the day it was taken back; `--dry-run` says what the invoice will owe and whether it reopens |
| `credit list --facility [--carrier] [--raised-after DAY] [--raised-before DAY] [--reversed] [--by-month] [--by-carrier] [--out PATH] [--export PATH]` / `credit for-invoice --invoice [--out PATH]` | read the credit notes, only those raised inside a window of days, added up by the month each was raised in or per carrier, as a sheet, as a page of either roll-up, as the page of credits against one invoice, or the same rows or roll-up as CSV |
| `refund create --invoice --amount --reason [--refunded-at] [--dry-run]` | send money back to a carrier against an invoice |
| `refund create --payment --amount --reason [--refunded-at] [--dry-run]` | send back money a receipt held and no invoice used; `--dry-run` says what would go out |
| `refund list --payment [--export PATH]` | list the money sent back from one receipt, as a table or CSV |
| `refund list --invoice [--export PATH]` | read the refunds against one invoice, as a table or CSV |
| `dispute open --invoice [--line] --reason` | record an objection |
| `dispute list --invoice [--out PATH]` | the disputes on one invoice, as a table or as the page a site attaches to a reply, with what was decided on the ones already answered |
| `dispute pending [--carrier] [--facility] [--as-of DAY] [--by-carrier] [--by-month] [--out PATH] [--export PATH]` | every objection still open, as a table, as the sheet the office works down with how long each has waited, rolled up per carrier or by the month it was raised, or as CSV |
| `dispute accept --id --credit [--note] [--dry-run]` / `dispute reject` / `dispute withdraw` | resolve a dispute; the credit lowers a draft invoice or raises a credit note on an issued one, and `--dry-run` shows what accepting would leave owing |
| `report digest --as-of [--days] [--out PATH]` | the week as one page: totals, per-site rows, the carriers most late, and what was billed, credited and collected |
| `report portfolio --as-of [--out PATH] [--export PATH]` | every site's open invoices, outstanding, overdue, disputes and trailers on site, as a table, a page or CSV |
| `report utilization --facility --start --end [--export]` | booked time per door, as a table or a CSV |
| `report idle --facility --start --end [--export]` | days each door sat with nothing booked, with the longest empty stretch, in the site's own clock, as a table or a CSV |
| `report dormant --facility --as-of [--days N] [--export]` | the doors that took no booking at all in the last N days (default 30), as a table or a CSV |
| `report duplicates` | carrier accounts that share a contact email or an SCAC, as a table or JSON |
| `report off-hours --facility --start --end [--export]` | live bookings that no longer fit the site's calendar: on a closed day, or outside the opening hours set after the booking was made, as a table or a CSV |
| `report peak --facility --start --end [--by-weekday] [--export]` | booked minutes against open door-minutes, hour by hour in the site's clock, summed or split by weekday, as a table or a CSV |
| `report dwell --facility --start --end [--carrier] [--by-month] [--export]` | dwell per carrier, cut by the month the trailer arrived when `--by-month` is given |
| `report refunds --facility --start --end [--carrier] [--by-week] [--by-month] [--by-quarter] [--out PATH]` | money sent back to carriers in a period, per carrier, week by week, month by month or quarter by quarter, as a table, a page with each refund and its reason, or the month cut as a page |
| `report held --as-of [--carrier] [--facility] [--out PATH] [--export PATH]` | money still held on account, with how long each receipt has been held, as a table, a page for one site or CSV |
| `report unbilled --facility --start --end [--export]` | the stays that finished in the period and no invoice line covers |
| `report lines --facility --start --end [--export]` | what each kind of invoice line billed in a period, with the lines, the minutes and the money |
| `report tax --facility --start --end [--by-month] [--all-sites] [--export PATH]` | the sales tax billed in a period, net of the tax the credits raised in it gave back, from issued invoices only, as a table, a month-by-month cut or a CSV |
| `report credits --facility --start --end [--carrier] [--by-reason] [--export]` | the credit notes raised in a period, with the invoice each reduced, the amount and the reason, as a table or a CSV |
| `report stale-drafts --facility --as-of [--days N]` | draft invoices nobody has issued, oldest first, with the carrier, the period, the age and the total |
| `report drift [--carrier] [--as-of DAY] [--out PATH] [--export PATH]` | each carrier's statement against the invoices behind it, as a table, a page the office works down or CSV |
| `report aging --facility --as-of [--carrier] [--by-carrier] [--by-month] [--months N] [--by-quarter] [--quarters N] [--out PATH] [--export PATH]` | outstanding invoices by age, as a table, a per-carrier view, the age bands at each of the last month or quarter ends, a page or CSV |
| `report due --facility --as-of [--carrier] [--within DAYS] [--by-carrier] [--by-month] [--out PATH] [--export PATH]` | invoices falling due in the next days, with what each still owes, as a table, a per-carrier roll-up, a month-by-month forecast, a page of any of the three, or CSV |
| `report late --facility --as-of [--carrier] [--grace] [--rate-bps] [--by-month] [--out PATH] [--export PATH]` | what is overdue and what a late charge would be at an annual rate, as a table, a month-by-month cut, a page or CSV of either |
| `report detention --facility --start --end [--carrier] [--by-week] [--by-month] [--by-quarter] [--by-carrier] [--out PATH] [--export PATH]` | detention billed per carrier, week by week, month by month or quarter by quarter by the period each trailer left, or each carrier's months beside each other, as a table, a page or CSV |
| `report reconciliation --facility --start --end [--carrier] [--out PATH] [--export PATH]` | receipts, refunds, net and money still held, per carrier, as a table, a page or CSV |
| `report facility-reconciliation --facility --start --end [--carrier] [--by-week] [--out PATH] [--export PATH]` | the same money for one site, by carrier or week by week, as a table, a page or CSV |
| `report cash --facility --start --end [--carrier] [--by-month] [--by-quarter] [--out PATH] [--kind]` | money in and out in the period, applied or still held, month by month or quarter by quarter, as a table, JSON or a page for the month cut; `--kind` narrows it to receipts or refunds |
| `report statement --carrier --start --end [--by-week] [--by-month] [--by-quarter] [--out PATH] [--export PATH]` | one carrier's account: billed, credited, paid, with a running balance, or cut into weeks, months or calendar quarters, as a table, a page to send or CSV |
| `report free-time --facility --start --end [--carrier] [--by-month] [--export PATH]` | how much of each finished stay the contract's free window covered, per carrier with the share that ran past it, cut by the month each trailer arrived in when `--by-month` is given |
| `report write-offs --facility --start --end [--carrier] [--by-month] [--all-sites] [--export PATH]` | the money the site stopped carrying in the period, per carrier, with the rows behind it on `--export` |
| `report promises --facility --start --end [--carrier] [--by-month] [--all-sites] [--export PATH]` | what carriers promised in the period and how much of it held, per carrier, cut by the month the money was promised for, with the rows behind it on `--export` |
| `report credit-limits [--carrier] [--over-only] [--as-of MOMENT] [--export PATH]` | what each carrier may owe, what it owes across every yard, and the room left; the accounts past their limit come first, and `--over-only` names just those | `--as-of` reads the ceiling against the balance the account carried at that moment.
| `report credit-moves --start --end [--carrier] [--export PATH]` | the ceiling decisions the site took in a window, newest first: what the figure was, what it became, and whether the move tightened the account |
| `report worklist --facility --as-of WHEN [--carrier] [--kind KIND] [--out PATH] [--export PATH]` / `report worklist --all-sites --as-of WHEN` | the calls one site makes on that day, in the order it makes them: a promise the carrier did not keep, then a dispute blocking a bill, then an account past its credit limit, then the bills that are simply late, with the rows on `--export` or the grouped page on `--out`; `--kind` narrows it to promises, disputes, limits or late bills, and `--all-sites` ranks every site's calls in one list, named with the site |
| `report promises --facility --past-due [--carrier]` | the promises whose day has passed and nobody has closed, soonest day first: the calls to make this morning |
| `report collection --facility --start --end [--carrier] [--by-month] [--by-quarter] [--export PATH]` | how many days each carrier took to pay the invoices it settled in the period, as days per carrier and as the site's own money-weighted figure, cut by the month or the quarter the money landed in |
| `report scorecard --facility --start --end [--carrier] [--grace] [--by-month] [--out PATH] [--export PATH]` | booking outcomes and punctuality per carrier, as a table, a page or CSV, cut by calendar month when `--by-month` is given |
| `report close --facility --month YYYY-MM --out DIR [--export]` / `report close --all-sites --month YYYY-MM --out DIR` | a site's month close written into one folder - the aging page at the month end, whose money is held, the credits raised in the month, what the month billed, and a cover naming the figures - or every site's close into a folder each with a cover comparing them; `--export` writes the figures as CSV beside the pages |
| `report exposure --facility --as-of [--carrier] [--by-carrier] [--out PATH] [--export PATH]` | detention accruing on trailers still on site, per trailer or rolled up per carrier, as a table, a page or a CSV |
| `report overstay --facility --as-of [--carrier] [--export PATH]` | the trailers already past their contract's free time and still on site, with the free time beside the dwell, furthest past free time first, as a table or a CSV |
| `export free-time --out PATH --facility --start --end [--carrier]` | the free window each carrier's finished stays used, one row per carrier, with the share that ran past it |
| `export promises --out PATH --facility --start --end [--carrier]` | the days carriers said they would pay on in the window, one row per promise, with how each one ended |
| `export collection --out PATH --facility --start --end [--carrier]` | the invoices paid in the window, one row each, with the days between the invoice going out and the money arriving |
| `export carriers --out PATH` | carriers to CSV; every export and every `--out`/`--export` path refuses a file that is already there unless `--force` is given |


| `export appointments --facility --start --end --out PATH` | appointments to CSV |
| `export visits --facility --start --end --out PATH` | visits to CSV, one row per stay |
| `export gate-events --facility --start --end --out PATH` | gate events to CSV, one row per event, in the columns `import gate-events` reads |
| `export invoices --facility --out PATH` | invoices to CSV |
| `export contracts --facility [--carrier] --out PATH` | a facility's rate cards to CSV, in the columns `import contracts` reads |
| `export doors --facility --out PATH` | a facility's doors to CSV, in the columns `import doors` reads |
| `export shipments --facility --out PATH` | a facility's freight to CSV, in the columns `import shipments` reads |
| `export statement --carrier --start --end --out PATH` | one carrier's account as CSV rows, with the balance after each |
| `export receipts --facility --start --end [--carrier] --out PATH` | money that arrived, with what it settled and what it still holds |
| `export aging --facility --as-of [--carrier] [--by-carrier] --out PATH` | the age bands as CSV, site-wide or one block per carrier |
| `export due --facility --as-of [--carrier] [--within DAYS] --out PATH` | the due list as CSV rows, with the day each invoice falls due and what it still owes |
| `export refunds --facility --start --end [--carrier] --out PATH` | money sent back, with the receipt it came from |
| `import carriers --file PATH` | carriers from CSV |
| `import appointments --file PATH` | appointments from CSV |
| `import gate-events --file PATH [--facility ID]` | gate events from CSV; `--facility` rebuilds the yard at the site being loaded |
| `import receipts --file PATH --facility ID` | money that arrived, from CSV, as money on account; a receipt that was applied to a bill is rejected because its allocations are not in the file |
| `import contracts --file PATH` | detention contracts from CSV, drafted and left inactive |
| `import doors --file PATH [--facility ID]` / `import shipments --file PATH` | a site's doors, and its freight, from CSV; `--facility` loads a doors file into the site being built rather than the one named in the file |
| `errors log [--limit N]` | the crashes the site recorded for itself, newest first |

An import that accepts some rows and refuses others exits 1 and prints the
report; a file whose header is missing a required column exits 2.

A contract import takes the columns `facility_id`, `carrier_id`, `code`,
`effective_from`, `effective_to`, `free_minutes`, `per_diem`,
`increment_minutes` and `max_per_diem`, with an empty cell meaning "no end
date" or "no cap". A date or a wall-clock time with no offset on it is read on
the site's own clock, because a rate sheet is typed by a person; a cell that
carries an offset is taken as given. Every row lands as a draft, so an import
never starts billing by itself, and a row that overlaps a live term for the
same carrier is refused by name while the rest of the file is kept.

### `money check`

`money check --codes` lists every rule the check can report, and `--code CODE`
(repeatable) narrows the run to the ones being triaged; an unknown code is refused
rather than answering with an empty list.

    bayline money check [--json]

Asks the stored rows what no screen can: is a receipt applied for more than it
held, does money sit on an invoice that was voided, is an invoice marked paid while
something is still outstanding, was an invoice covered but left open. A clean site
says so and exits 0; a problem is printed with its code and exits 2, so a nightly
run can mail it.

### `payment receive` and `payment allocate`

    bayline payment receive --invoice INVOICE --amount 300.00 --reference CHQ-1041
    bayline payment allocate --id RECEIPT --invoice INVOICE --amount 50.00

A carrier's cheque usually covers several invoices. `invoice pay` records the
money and applies all of it to the invoice it names; this applies part of an
existing receipt to another invoice of the same carrier. Refused: an amount
larger than the invoice still owes, an amount larger than the receipt still
holds, a voided or draft invoice, and an invoice belonging to another carrier.
An invoice that is covered closes itself. `payment show --id` lists what one
receipt has been applied to and what is left unallocated, and `payment unapplied`
lists every receipt in that state with the total the site is holding.

### `errors log`

    bayline errors log [--limit N] [--json]

Lists the unexpected failures the site recorded for itself, newest first: when,
the exception type, and its message. A refused command is not in here; only
crashes are. Reads `$BAYLINE_ERROR_LOG` when it is set, otherwise the
`<database>-errors.jsonl` file beside the database. A site that has never
crashed prints `no unexpected failures recorded` and exits 0.
