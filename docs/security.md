# Security and data handling

## Files and permissions

- A database file is created with mode `0600`; opening one that other users can
  read is refused rather than silently tolerated.
- Backups are created with mode `0600`, and restoring refuses to overwrite an
  existing file.
- Every page the tool prints for a human (`invoice document`, `invoice remind`,
  `report statement --out`, `report digest --out`) is written with mode `0600`.
- Nothing is written outside the database path the operator names, except the
  files a command is explicitly asked to write: an export's CSV, a document's
  `--out`, and the reminder directory.
- A path that is not a database (a directory, a text file, a file with a
  too-open mode) is refused with `E_STORAGE` and a sentence, never a traceback;
  `tests/integration/test_boundaries.py` holds each of those answers.

## Identity and audit

Every mutation writes an audit row: when, who, which action, which record, and a
small JSON detail. The actor comes from `--actor` or `BAYLINE_ACTOR`.

The actor is **attribution, not authentication**. Bayline runs on an operator's
workstation and does not verify who typed the name; anyone who can run the
command can claim any actor. Segregation of duties is therefore advisory: the
trail makes review possible, it does not prevent a determined operator from
acting under another name. Deployments that need real separation must put the
database behind a service that authenticates callers.

## Secrets

Bayline needs no credentials to run. It reads no secret from the environment,
and the only environment variables it honours are `BAYLINE_DB`, `BAYLINE_ACTOR`,
`BAYLINE_TIMEZONE`, `BAYLINE_LOG_LEVEL`, `BAYLINE_REMINDER_DIR` and the optional
`BAYLINE_SENTRY_DSN`. `.env.example` documents them;
`.env` is ignored by git.

## Data at rest and in transit

The database is plain SQLite: anyone with the file can read it. Bayline does not
encrypt it. Operators who need encryption should place the file on an encrypted
volume. Bayline never sends data over the network.

## Input handling

- Every SQL value is a bound parameter; identifiers never reach SQL as text.
- Money is parsed exactly and a fraction of a cent is refused, never rounded.
- Timestamps must carry an offset or be interpreted in an explicit zone.
- CSV imports are row-bounded and header-checked, and a bad row is refused with
  its line number instead of being coerced.

## Logging

Log lines are JSON on stderr, produced by structlog. They carry the level, the
timestamp, the event and the bound context (actor, command); they never carry
money amounts, carrier contact details or row contents.
