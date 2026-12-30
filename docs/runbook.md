# Runbook

## Daily checks

```bash
bayline --db /data/site.db health          # schema, integrity, writability
bayline --db /data/site.db report aging --facility NORTH --as-of 2026-03-31T00:00:00
```

`health` exits 0 when the site is usable and 2 when it is not; a container
healthcheck can use it directly.

## Opening hours

```bash
bayline --db /data/site.db facility hours set --id <facility-id> \
  --window Monday=06:00-10:00 --window Monday=12:00-18:00
bayline --db /data/site.db facility hours show --id <facility-id>
```

A site may open more than once a day. Windows on the same weekday must not
overlap, and a booking must fall entirely inside one of them.

## Month-end billing

```bash
bayline --db /data/site.db invoice draft \
  --facility NORTH --carrier ACME \
  --start 2026-03-01T00:00:00 --end 2026-04-01T00:00:00 --tax-bps 0
bayline --db /data/site.db invoice list --facility NORTH --status draft
bayline --db /data/site.db invoice issue --id <invoice-id>
```

A draft is the review point: check the lines against the gate log before issuing.
An invoice that was raised in error is voided, never deleted.

## A carrier disputes a charge

```bash
bayline --db /data/site.db dispute open --invoice <invoice-id> --line <line-id> \
  --reason "Trailer left before free time ended"
bayline --db /data/site.db dispute pending
bayline --db /data/site.db dispute accept --id <dispute-id> --credit 25.00 --note "Goodwill"
```

The credit may not exceed the contested amount; a larger figure is refused. An
accepted credit adds a credit line to the invoice and lowers its total, so a
credit only lands on a draft invoice. On an issued invoice the command refuses
and asks you to void it and draft a corrected one, because the carrier already
holds the original document.

## Backup and restore

```bash
bayline --db /data/site.db db backup --to /backups/site-2026-03-31.db
bayline db verify --file /backups/site-2026-03-31.db
bayline db restore --from /backups/site-2026-03-31.db --to /data/restored.db
```

`verify` runs an integrity check and confirms the schema version matches the
build. `restore` refuses an existing target, so restoring is never destructive by
accident. Take a backup before any upgrade and keep it until the upgrade has
been exercised.

## Upgrade

1. Stop writers.
2. `bayline --db /data/site.db db backup --to /backups/pre-upgrade.db`
3. Install the new version.
4. `bayline --db /data/site.db db migrate`
5. `bayline --db /data/site.db health`

A migration that fails leaves the schema at the last applied version; the backup
is the way back.

## When something looks wrong

- `E_CONFLICT` on a booking: another live appointment already holds that door or
  that carrier in the window. `appointment list` shows what is there.
- `E_INVALID_TRANSITION`: the appointment, shipment, invoice or dispute is not in
  a state that allows the move; the message names the states it can reach.
- `E_VALIDATION`: a value broke a documented rule; the message names the field.
- `E_STORAGE`: the database is missing, unreadable, or not writable. Run `health`.

## A site looks wrong on the dashboard

1. `bayline health --db PATH` first: a failing check means the numbers are not
   worth reading yet.
2. `bayline metrics` for the snapshot a human can read, or
   `bayline metrics --prometheus` for exactly what the scrape sees.
3. If the scrape is stale, check the cron entry and that
   `/var/lib/node_exporter/textfile/bayline.prom` has a recent mtime: the file is
   rewritten whole on every run, so an old timestamp means the command stopped.

## The Monday page

`bayline report digest --as-of <now>` prints the week on one page: what every
site is owed, the carriers most in arrears, the disputes still open, and what the
week billed, credited and collected. Add `--out` to write it as a 0600 file, which
is what a cron entry does before mailing it:

    0 7 * * 1  bayline report digest --as-of "$(date -Iseconds)" --out /var/lib/bayline/week.txt

`--days` widens the movement window past the default seven when a holiday week
needs covering.

## Reading the log

Every run writes its log to stderr as one JSON object per line, with the actor and
the command on each record, so a collector needs no parser:

    BAYLINE_LOG_LEVEL=INFO bayline --actor amira invoice issue --id inv_1 2>>/var/log/bayline.log

The default level is `WARNING`, so a healthy site is silent: `DEBUG` logs the
parsed command, and an unexpected failure is one `command failed unexpectedly`
record carrying the error type before the `E_INTERNAL` line on stderr. The
command's answer stays on stdout, which is why `--json` output can be piped
straight into `jq`. A long-lived host usually ships the stream to journald or a
collector rather than keeping the file.

## When one cheque pays several invoices

A carrier's cheque often covers more than one invoice, so money and the invoices it
settles are recorded separately:

    bayline payment receive --invoice NORTH-2026-00012 --amount 1250.00 --reference CHQ-4411
    bayline payment allocate --id pay_... --invoice NORTH-2026-00012 --amount 400.00
    bayline payment allocate --id pay_... --invoice NORTH-2026-00007 --amount 600.00
    bayline payment show --id pay_...

`receive` records what arrived and applies nothing; each `allocate` says which
invoice it paid and by how much, and an invoice closes itself once it is covered.
Whatever is left is unallocated, which is the normal state for a cheque written for
a little more than was owed: allocate it against the next invoice rather than
editing the old one. Refused, with the reason in the message: more than the invoice
still owes, more than the receipt still holds, a voided invoice, another carrier's
invoice. An invoice that carries allocations cannot be voided; give the money back
with a credit note instead.

## Chasing the money

`bayline invoice remind --facility NORTH --as-of <now>` writes one plain-text
letter per carrier whose invoices are past their due date, showing each invoice
with its age and the total still owed after credits and receipts. With
`BAYLINE_REMINDER_DIR` set it needs no arguments beyond the facility, so a nightly
cron entry is enough:

    15 6 * * *  bayline invoice remind --facility NORTH --as-of "$(date -Iseconds)"

The letters land as 0600 files named `<CARRIER>-reminder-<date>.txt`; whatever
mails them out is the operator's own choice, and a run with nothing overdue
writes nothing and says so.

## One carrier at a time

Chasing an account, or answering a carrier who calls about its own bill, is the
same set of questions. Each of them takes `--carrier`, and each answers from the
same rules the whole-site report uses:

    bayline invoice list --facility NORTH --carrier <id> --status issued
    bayline report aging --facility NORTH --as-of <now> --carrier <id>
    bayline report exposure --facility NORTH --as-of <now> --carrier <id>
    bayline report detention --facility NORTH --start <from> --end <to> --carrier <id>
    bayline payment unapplied --carrier <id>
    bayline report cash --facility NORTH --start <from> --end <to> --carrier <id>

The invoice list shows a balance per row, so the first command is usually enough
to see whether there is anything to chase. `invoice show --id <id>` then prints
the credited, received and outstanding figures for the invoice in front of you.

The tables are for reading: they name a carrier by its code and an invoice by its
number. `--json` keeps the identifiers, because that is what a script joins on.

## Does the money still add up

    bayline money check

Reads the stored invoices, receipts and allocations and reports any row that breaks
a rule the product promises: a receipt applied for more than it held, money on an
invoice that was voided, an invoice marked paid that still owes, an invoice covered
but left open. It prints nothing when the books close and exits 2 when they do not,
so a weekly cron entry can mail the answer:

    30 7 * * 1  bayline money check | mail -s "bayline money" ops@example

## Failures nobody was watching

Every unexpected failure is appended to a JSON-lines file beside the database
(`site-errors.jsonl` for a `site.db`), whatever else is configured. The morning
after an unattended night, `bayline errors log` lists the newest ones with the
release they came from, and `--limit` widens the window:

    0 7 * * *  bayline errors log --limit 50 | mail -s "bayline crashes" ops@example

The file is capped at 1 MiB: past that the current file is renamed to
`site-errors.1.jsonl` and a fresh one starts, so a crash loop cannot fill the
disk and the previous run is still there to read. Point `BAYLINE_ERROR_LOG`
somewhere else if the database directory is not where you keep logs.

Set `BAYLINE_SENTRY_DSN` to a Sentry-compatible project and an unexpected
failure is reported there with the release it came from. Leave it unset and
nothing is imported or sent: a site that does not want a third party in the
loop pays nothing for the option. A refused command (bad argument, conflict,
missing row) is the product working and is never reported, so what arrives in
the tracker is only what needs a person.

If the variable is set but `sentry-sdk` is missing, the command fails with
`E_ERROR_REPORTING` and names the extra to install (`bayline[observability]`),
rather than silently not reporting.

## The morning list

The day starts with one list rather than four reports:

    bayline report worklist --facility NORTH --as-of "$(date -Iseconds)"

It carries the three things a collector would otherwise open a report for, in the order the
calls are made. A promise the carrier did not keep comes first: the site agreed to wait until
a day, the day went by, and nothing arrived. Then a dispute still open on a bill, because the
money is blocked until it is answered. Then the bills that are simply late, oldest first. Each
row carries the money beside it, and `--kind promise|dispute|chase` narrows the list to one of
the three when a call is about one of them.

A bill a carrier promised to pay is not on the list while the promise holds, and the reminder
letter leaves it out for the same reason: the site said it would wait. The promise's own day
puts it back, so a promise that was not kept turns into a call without anybody having to
remember it. `--ignore-promises` on `invoice remind` is for the run that wants the whole
overdue list anyway.

A group with more than one yard reads one list, not one per yard:

    bayline report worklist --all-sites --as-of "$(date -Iseconds)"

The oldest broken promise anywhere comes first, and every row carries its site, because the
same carrier can be late at two yards and the two calls are different ones. `--out` writes the
same list as a page a supervisor can read over a shoulder, and `--export` writes it as rows
for whoever works it in a spreadsheet.

## What a carrier promised

A carrier that says "the cheque clears on the 15th" is a fact worth keeping:

    bayline invoice promise --id <invoice> --amount 250.00 --for 2026-04-15 --note "cheque"
    bayline invoice promises --id <invoice>

Nothing moves when a promise is recorded: the invoice keeps its total and its balance, and the
site gains a day it agreed to wait until. The promised amount cannot pass what the invoice
still owes, the day cannot be one that has already gone by, and a bill is waited on for one day
at a time - a second open promise is refused, because the collector would have two days to
wait for and no way to say which one the carrier meant.

The promise ends once, and how it ended is what the reports read:

    bayline invoice promise-keep --id <promise>              # the money arrived on the day
    bayline invoice promise-break --id <promise> --reason "paid half instead"

`report promises --facility NORTH --start <from> --end <to>` adds them up per carrier: how many
were given, how many were kept, broken or still open, what the kept ones were worth, and how
late this carrier is on the promises it keeps - zero for one kept on its day, negative for one
paid early, and nothing at all for a carrier that has kept none. `--past-due` is the other
reading: the promises whose day has passed, that nobody closed and whose bill still owes
something, which is the list of calls to make this morning.

## A limit on one account

A carrier that keeps promising and never pays is a credit decision, so the site records it:

    bayline carrier set-limit --id <carrier> --limit 5000.00

The figure is what the site is willing to have outstanding for that account across every yard
it is billed at, and `invoice issue` refuses a bill that would pass it - the balance, the limit
and the bill are all in the refusal. `--limit 0` removes the limit again. A carrier that was
never given one is never held, so a site that has not made the decision sees no change.

The carrier page shows the limit beside the balance, and `carrier show --json` carries
`credit_limit_cents` for a script that wants to watch the room left rather than the balance.
