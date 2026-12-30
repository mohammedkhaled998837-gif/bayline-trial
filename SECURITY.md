# Security

## Reporting a problem

Write to the maintainer with the version, what you ran, and what happened. Please
do not open a public issue for a vulnerability before there is a fix.

## What is audited, and where

`scripts/audit_runtime.py` exports the locked runtime set - the packages
`pip install bayline` brings in, plus the optional extras - and runs `pip-audit`
against exactly that. It blocks the build, and it is deliberately not part of
`scripts/release.py`, because it needs the network and a machine that cuts a tag
may have none. The gate is described in `CONTRIBUTING.md` and pinned by
`tests/unit/test_gate_consistency.py`.

Auditing the runtime set rather than the whole environment is the point: the
development toolchain is not installed on a site's server, so a finding there is
not a finding in the product.

## Development-only findings

These are recorded rather than fixed, because they are not installed with the
package:

| Package | Version | Advisory | Why it stays |
| --- | --- | --- | --- |
| filelock | 4.1.0 | CVE-2026-144388 | Reaches the tree only through the development toolchain (pytest's virtualenv support). The resolver picks 4.1.0 for Python 3.10 because every later release requires 3.11, and the fixed line is 4.3.0. It is never installed with `bayline`, so the runtime audit above does not see it. Raising the floor to 3.11 would drop a Python version the package supports, which is a decision about who can run it, not a security fix. |

Nothing in this table is exempted from a gate by name: the runtime audit simply
does not cover packages that are not part of the runtime.
