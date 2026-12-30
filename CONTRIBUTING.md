# Contributing

## Setting up

```bash
uv sync --locked --extra dev
```

The lockfile is committed; `--locked` refuses to resolve anything new, so a
dependency change is a deliberate edit to `pyproject.toml` followed by
`uv lock`.

## Before you open a change

1. `uv run pytest` is green and coverage does not fall.
2. `uv run ruff check src tests` and `uv run ruff format --check src tests`
   are clean.
3. `uv run mypy` reports no issues.
4. `uv run python scripts/duplication_check.py src tests` stays under the committed
   ceilings in `scripts/duplication_ceilings.json`.
5. `uv run ruff check --select S src` reports nothing and `uv run pylint
   src/bayline` scores 10. Both block the build and the tag.
6. Documentation matches the code: a new flag, default or example is added to
   `docs/command-reference.md` and pinned by a test.

## The gates

There are two kinds, and each belongs to exactly one list:

- **Local gates** run on any machine with no network and no docker: `pytest` with
  the coverage floor, `ruff check`, `ruff format --check`, `mypy`, `ruff check
  --select S src`, `pylint`. They block the build *and* the tag, because
  `scripts/release.py` runs the same commands before it tags.
- **CI-only gates** need the network or docker: `pip-audit`, the container build
  and the smoke test of the image. They block the build and are deliberately not
  on the release machine, which may have neither.

A gate is never marked `continue-on-error` to get past a failure. The one exception
is the duplication report, which is red by a recorded decision: the numbers print on
every run and the ceilings stay where they are. `tests/unit/test_gate_consistency.py`
reads both sides and fails if they drift.

## Cutting a release

`scripts/release.py` is the only thing that may create a tag. It runs the local
gates, records them against the commit they were measured on, and tags that
commit. The record lives in `.git/bayline-release-gates.json` and names the
commit, the version, every gate with its result, when it was written, and a hash
over all of it.

The suite is measured in two calls, because one call outlasts the tool that runs
it. A release therefore looks like this:

    uv run --locked python scripts/release.py 0.9.0 --gate tests
    uv run --locked python scripts/release.py 0.9.0 --gate sweep
    uv run --locked python scripts/release.py 0.9.0 --reuse-gates

The first two record one gate each and stop. The third keeps what the commit
already passed, runs the rest, and tags when the record is complete. `--tag` tags
from a finished record without running anything, and refuses when the commit has
moved, the version differs, a gate is missing or red, the hash disagrees, or the
record is more than thirty minutes old. `--dry-run` stops before the tag.

After the tag the script writes `<repo>.bundle` with the whole history and prints
the path. A failure there does not take the tag back; it prints the command to
write the bundle by hand.

## Updating dependencies

`uv.lock` is the record of what ships, so it moves in its own change:

1. `uv lock --upgrade` (or `--upgrade-package NAME` for one), then
   `uv sync --locked --extra dev` so the environment matches the lock.
2. Run the local gates above, then `uv run --locked python scripts/audit_runtime.py`,
   which is `pip-audit` over the packages a site installs. A finding in the runtime
   set is fixed by upgrading it, or recorded in `SECURITY.md` with its advisory and
   the reason it cannot move.
3. If the change drops or adds a Python version, say so in the `CHANGELOG` entry:
   it decides who can run the package.

A finding that only exists in the development toolchain is not a finding in the
product; it is recorded in `SECURITY.md` rather than exempted from a gate.

## How the code is organised

- `bayline/domain/` holds entities, validation and pure rules. No SQL, no
  printing, no clock reads.
- `bayline/store/` owns SQLite: connections, migrations, repositories, backup.
- `bayline/services/` runs use cases: open a transaction, apply domain rules,
  write, record an audit entry.
- `bayline/cli/` parses arguments, calls one service and formats the answer.

A change that needs SQL belongs in a repository; a change that needs a rule
belongs in the domain; a change that needs both belongs in a service.

## Commit messages

Short, descriptive, imperative. Conventional prefixes (`feat:`, `fix:`,
`refactor:`, `test:`, `docs:`, `chore:`) are welcome where they fit naturally.
