# Architecture

Bayline is one Python package with four layers. A change is placed in the layer
that owns the knowledge it needs, and dependencies only ever point inward.

```
cli/        parse arguments, call one service, format the answer
services/   open a transaction, apply rules, write, record the audit entry
domain/     entities, validation, state machines, money and time arithmetic
store/      SQLite connection, migrations, repositories, backup
```

## Layers

**Domain** (`bayline/domain/`) holds dataclasses and pure functions. It never
opens a database, never prints, and never reads the clock: callers pass the
instant they mean. Every rule that decides money, state or scheduling lives
here, so the CLI, the CSV importer and any future surface answer identically.

**Store** (`bayline/store/`) owns SQLite. `Database` wraps one connection and
one transaction scope: `BEGIN IMMEDIATE` for the outermost scope, a savepoint
for a nested one, and `execute` refuses to run outside a scope. Repositories
take and return domain dataclasses; no SQL leaks upward. Migrations are numbered
SQL files applied in order, each in its own transaction, contiguity-checked
before anything runs.

**Services** (`bayline/services/`) implement use cases. A service validates,
opens a transaction, re-reads the rows it is about to change inside that
transaction, applies the domain rule, writes, and appends an audit entry with
the actor.

**CLI** (`bayline/cli/`) parses arguments, converts text into domain values
(money into integer cents, instants into UTC), calls one service and renders
either a table or JSON. `main` is the only place that maps a failure to a
process exit status.

## Data model

Facilities own doors, shipments and appointments. Carriers own contracts.
Contracts carry tiers. Gate events reference an appointment and a trailer; visits
are derived from them by pairing arrivals with departures. Invoices hold lines,
each line points back at the appointment that caused it, and disputes point at
an invoice or a single line.

Money is always integer USD cents. Instants are always UTC; a facility's zone is
used only to read and print wall-clock times.

## Why the derived pieces are derived

Visits and detention charges are never stored as independent facts. A visit is
the interval between two events, and a charge is a function of that interval and
the contract in force at arrival. Storing them would create a second copy of the
truth that could drift; recomputing them keeps one home per fact. Invoices are
the exception: they freeze what was billed, because a carrier must be able to
read the same numbers months later.

## One home per number

"What is still owed on this invoice" is credit notes plus receipts subtracted from
the total, and the statement, the aging report, the reminder letter, the portfolio
and the digest all show it. `services/billing.py` is the only place that computes
it; every surface calls it, so two screens cannot disagree about the same invoice.
The same rule keeps the derived reports honest: the digest asks the portfolio and
the reminders for their numbers instead of recomputing them.

Documents are rendered in `domain/documents.py` from records a service has already
read: a fixed-width page, no database, no clock. That is why an invoice page, a
reminder letter, a statement and the weekly digest can be tested by handing the
renderer a value and reading the text back.

## Dependency pinning

`pyproject.toml` states the ranges the package supports; `uv.lock` records the
exact versions that resolution produced. CI runs `uv sync --locked`, the image
is built with `uv sync --locked --no-dev`, and contributors run the same
command, so every environment installs the same set. A dependency change means
editing the range and running `uv lock`, which makes the upgrade a reviewable
commit instead of a surprise on the next run.

## Reporting failures

`bayline.error_reporting` is the only place that knows about the error tracker.
It is imported always and imports the SDK never, unless a DSN is set. The CLI
hands it one call per unexpected exception; typed refusals never reach it. That
keeps the optional dependency optional in fact, not just in packaging.

## The morning list

`services.worklist` composes three reads that already existed - the promise report's list of
days that passed, the dispute repository's open rows, and the balance the invoice page shows -
and `domain.worklist` puts them in one order. No money is worked out there: the amount on each
row is the same balance every screen prints, which is why the worklist can never disagree with
the aging report about what a bill is worth.

The order is a decision the product makes once rather than one every operator makes every
morning: a promise the carrier did not keep, then a dispute blocking a bill, then the bills
that are simply late, each group by age and then by money. A bill a promise still holds is not
in the late group, because the site agreed to wait for it.

## The promise, and why it is not money

A promise to pay is the only row in the product that records a debt without moving it. That is
why it lives in its own table rather than as an invoice state: the invoice keeps its total, its
status and its balance, and the promise carries the day, the amount and the way it ended. Every
reader that asks "what is late" has to decide what to do with one, and the answer is written
down in one place per surface: the letter waits for the day, the digest keeps the money in its
overdue figure because that is the aging report's number, the worklist turns a passed day into
a call, and the money check names the rows no command would have written.

## Credit limits

`domain.carriers.over_the_limit` is the whole rule: the money the carrier would owe after the
bill against the limit recorded on the account. `invoice issue` asks it inside the same
transaction that issues the bill, so a refusal leaves nothing behind. The limit is measured
against what the carrier owes across every site, because it is one decision about one account,
and a carrier with no limit set is never over one - a site that has not made the decision sees
no behaviour change at all.
