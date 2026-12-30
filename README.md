# Bayline

Bayline is a command-line tool for small warehouse and cross-dock operators who
book carriers into a fixed set of dock doors and bill detention when a trailer
sits past its free time.

One SQLite database holds a whole site: facilities, doors, carriers, carrier
contracts, shipments, appointments, gate events, invoices, disputes and an
append-only audit trail. The tool answers the three questions an operator asks
every day: what is booked, what actually happened, and what should the carrier
be billed.

## What it does

- **Books trailers into doors.** A booking is a half-open window on one door for
  one carrier. Bayline refuses two live appointments on the same door, the same
  carrier in two places at once, a live visit on a yard position, an inactive
  carrier, and a shipment that belongs to a different carrier or facility.
- **Tracks the gate.** Arrivals, yard moves and departures are recorded as raw
  events; a visit is the interval between an arrival and its matching departure,
  so a correction is another event rather than an edit of history.
- **Prices detention.** Free time, a per-diem rate, an increment and escalation
  tiers come from the contract that was in force when the trailer arrived. Each
  started increment is charged, the total is capped by the contract when it sets
  a maximum, and every band becomes its own invoice line.
- **Bills, credits and receipts.** Invoices are drafted from the visits that
  departed in a period, numbered per facility and year, then issued with a due
  date. A booking can name the trailer's length, which is checked against the door's own
  limit; the flag is optional, so a desk that does not know the length yet is not blocked.
  date. A credit note reduces an invoice the carrier already holds, a receipt
  records money as it lands and closes the invoice only when the credits and the
  receipts cover it, and one function answers "what is still owed" for every
  screen that shows money. A debt that will never be paid is written off against
  the invoice, with the day and the reason, and taken back the same way when it
  comes alive again. Disputes name an invoice or one line, and an accepted
  dispute can never credit more than was contested.
- **Sends the paperwork.** `invoice document` prints an invoice as a page,
  `invoice remind` writes one overdue letter per carrier that owes, and
  `report statement --carrier CODE --start DAY --end DAY --out FILE` writes the account
  statement a carrier asks for. All
  three are fixed width, so they survive a plain-text email.
- **Reports.** Door utilisation, dwell and punctuality per carrier, invoice
  aging, what carriers promised to pay and how late they keep it
  (`report promises`), the calls one site makes today in the order it makes them
  (`report worklist`), how many days each carrier takes to pay (`report collection`), how much of
  each stay the contract's free window covered (`report free-time`), detention
  totals, a carrier statement, detention accruing on trailers still on site, every
  site's money in one table, and the week as a single page (`report digest`) for
  the Monday review.
- **Moves data.** CSV export and row-wise CSV import for carriers, appointments
  and gate events; verified backup and restore of the whole database.

## Configuration

Every command reads these from the environment; a flag on the command line wins.

| Variable | Meaning |
| --- | --- |
| `BAYLINE_DB` | the site database every command opens |
| `BAYLINE_ACTOR` | who is making the change, recorded in the audit trail |
| `BAYLINE_TIMEZONE` | IANA zone used to read and print wall-clock times (default: the site's own zone) |
| `BAYLINE_LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING` (default), `ERROR`, `CRITICAL` |
| `BAYLINE_REMINDER_DIR` | where `invoice remind` writes its letters when `--out` is absent |
| `BAYLINE_SENTRY_DSN` | optional: also report unexpected failures to a Sentry project |
| `BAYLINE_ERROR_LOG` | optional: where the crash log lives (default: beside the database) |

Copy `.env.example` to `.env` and adjust it. The file is never committed, and CI
fails if one ever is.

## Install

```bash
uv sync --locked --extra dev
```

Python 3.10 or newer. The only runtime dependency is `structlog`, used for the
JSON log lines the commands write to stderr.

## Quick start

```bash
bayline db init --path site.db
export BAYLINE_DB=$PWD/site.db
export BAYLINE_ACTOR=amira
export BAYLINE_TIMEZONE=Africa/Cairo

bayline facility add --code NORTH --name "North Yard" --timezone Africa/Cairo
bayline carrier add --code ACME --name "Acme Freight" --email ops@acme.example
bayline door add --facility <facility-id> --code DOCK-1 --kind dock --trailer-limit-ft 53
bayline contract add --facility <facility-id> --carrier <carrier-id> --code STD \
  --from 2026-02-01T00:00:00 --free-minutes 120 --per-diem 50.00 --increment-minutes 1440
bayline contract activate --id <contract-id>
bayline appointment add --facility <facility-id> --carrier <carrier-id> \
  --door <door-id> --kind live --start 2026-03-02T10:00:00 --end 2026-03-02T11:00:00
```

Add `--json` anywhere for machine-readable output. Times without an offset are
read on the site's own clock, and printed on it: the zone is a property of the yard,
not a setting to remember. `--timezone` and `$BAYLINE_TIMEZONE` override it, which is
what to reach for when one database holds sites in different zones. Stored instants are
always UTC, and JSON carries both the instant and the site's reading of it.

## A day at the dock

The shape of a normal day, in the order an operator runs it:

```bash
# book a live unload on Monday morning
bayline appointment add --facility $F --carrier $C --kind live \
    --start 2026-03-02T09:00:00 --end 2026-03-02T10:00:00 --door $D

# the trailer arrives, moves to the door, and leaves
bayline gate record --facility $F --carrier $C --trailer TRL-1 --kind arrival --at 2026-03-02T09:10:00
bayline gate record --facility $F --carrier $C --trailer TRL-1 --kind departure --at 2026-03-02T13:40:00

# what is still free tomorrow morning, and when the next window opens at all
bayline appointment slots --facility $F --date 2026-03-03 --duration 90 --kind live
bayline appointment next --facility $F --from 2026-03-03 --duration 90 --count 3

# the rate sheet a carrier is disputing, and where it stands today
bayline contract show --id $K

# bill February and send the invoice
bayline invoice draft --facility $F --carrier $C --start 2026-02-01T00:00:00 --end 2026-03-01T00:00:00
bayline invoice issue --id $I
bayline invoice document --id $I --out invoice.txt

# a new year of rates arrives as a spreadsheet, and lands as drafts to review
bayline import contracts --file rate-sheets-2027.csv

# record the money when it lands, then chase what did not
bayline invoice pay --id $I --amount 20.00 --reference TRX-9
bayline invoice remind --facility $F --as-of 2026-03-20T06:00:00 --out letters/

# which hour of the day is full, before asking for another door
bayline report peak --facility $F --start 2026-02-01T00:00:00 --end 2026-03-01T00:00:00

# the Monday page, and where every site stands
bayline report digest --as-of 2026-03-23T07:00:00
bayline report portfolio --as-of 2026-03-23T07:00:00
```

## How it is built

Four layers, each with one job:

| Layer | Owns | Never does |
| --- | --- | --- |
| `domain/` | the rules: windows, transitions, detention arithmetic, money | touch a database |
| `services/` | one use case, one transaction | decide a rule |
| `store/` | SQL, migrations, the append-only audit trail | know what a booking means |
| `cli/` | arguments, exit codes, tables and JSON | contain business logic |

Money is integer cents everywhere, instants are UTC inside the product and the
operator's zone only at the edges, and a schema change is always a new migration
file. `docs/architecture.md` goes through the seams in more detail.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | the question was answered |
| 1 | the answer is a refusal or a partial result (conflict, illegal transition, partially imported file) |
| 2 | the input or the environment cannot support an answer (validation failure, missing database, storage problem) |

Every failure prints a stable code such as `E_CONFLICT` or `E_VALIDATION`, and
`--json` turns it into a payload with field-level details.

## Documentation

- [Command reference](docs/command-reference.md)
- [Architecture](docs/architecture.md)
- [Security and data handling](docs/security.md)
- [Runbook](docs/runbook.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## Releases

A `v*` tag runs `.github/workflows/release.yml`: the tagged tree is linted,
type-checked and tested, a wheel and sdist are built and installed once to prove
they work, the container image is pushed to GHCR under the tag, and a GitHub
release carries the artifacts.

## Watching a site

`bayline metrics --prometheus` writes the Prometheus text format, so a site that
already runs node_exporter needs no second exporter: a cron entry writes the
file and node_exporter's textfile collector serves it.

```cron
*/5 * * * * bayline metrics --prometheus > /var/lib/node_exporter/textfile/bayline.prom
```

Every unexpected failure is appended to a JSON-lines crash log beside the
database, and `bayline errors log` reads it back. To also send them to a
Sentry-compatible project, set `BAYLINE_SENTRY_DSN` and install
`bayline[observability]`; with the variable
unset nothing is imported and nothing leaves the machine.

`bayline health` is the other side of the same coin: it exits non-zero when the
database cannot be opened or a stored row fails its own checks, which is what
the container healthcheck and any uptime monitor call.

## Development

```bash
uv sync --locked --extra dev
uv run pytest
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy
uv run python scripts/duplication_check.py src tests
```

`uv.lock` is committed, so `--locked` installs exactly the versions CI runs.

A release is cut with the script, never by hand:

```bash
uv run python scripts/release.py 0.6.0 --dry-run   # every gate, no tag
uv run python scripts/release.py 0.6.0             # the tag
```

One of those gates is `scripts/fresh_install.py`: it builds an empty virtualenv,
installs the package into it with every extra, and runs the suite there. A
dependency missing from the extras, or a module that only imports because
something else pulled it in, fails there and nowhere else.

`tests/inventory.json` records every test file and the headings each guard file
must keep; `tests/unit/test_inventory.py` fails if a test file disappears, a file
loses tests, or the runbook loses a section. Regenerate it with
`uv run python scripts/test_inventory.py` after adding tests.

It refuses to tag a tree with uncommitted changes, a package or changelog version
that disagrees with the one asked for, a tag that already exists, or any red gate
(tests, lint, format, types, security rules).

CI blocks on tests, lint, types, the security scans and the dependency audit. The
duplication report runs on every build and prints its numbers, but it does not
fail the build: its ceilings are set where the remaining repetition would only
come out by breaking an abstraction, so the count is a number to watch rather than
a gate to satisfy.

## Licence

MIT. See [LICENSE](LICENSE).
