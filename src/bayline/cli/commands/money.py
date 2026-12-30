"""Money commands: ask the stored rows whether the books still close.

The screens agree with each other because they share one rule. This asks the data
itself: are there receipts applied twice, invoices left open after they were
covered, money on an invoice that was taken back.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    table,
    write_json,
    write_page,
)
from bayline.domain.documents_lists import render_findings
from bayline.services.integrity import check_money, summarise
from bayline.services.integrity_codes import MONEY_CODES
from bayline.services.integrity_types import MoneyProblem


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``money`` command group."""

    group = subparsers.add_parser("money", help="check that the stored money still adds up")
    actions = group.add_subparsers(dest="money_command", metavar="ACTION")

    check = actions.add_parser("check", help="report every row that breaks a money rule")
    check.add_argument(
        "--code",
        action="append",
        default=None,
        dest="codes",
        metavar="CODE",
        help="only this kind of problem; repeat for more than one",
    )
    check.add_argument(
        "--codes",
        action="store_true",
        dest="list_codes",
        help="list the codes the check can report, and change nothing",
    )
    check.add_argument(
        "--summary",
        action="store_true",
        dest="summary",
        help="count the findings per rule instead of listing every row",
    )
    check.add_argument(
        "--out", default=None, help="write the findings as the sheet the office works down"
    )
    check.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    check.set_defaults(handler=_check)


def _list_codes(context: Context, out: TextIO) -> int:
    """Name every rule the check can report, so a filter can be typed from the tool."""

    if context.as_json:
        return write_json(out, {"codes": list(MONEY_CODES)})
    for code in MONEY_CODES:
        out.write(f"{code}\n")
    return int(ExitStatus.OK)


def _grouped(problems: list[MoneyProblem]) -> list[tuple[str, list[tuple[str, str]]]]:
    """The findings gathered by rule, in the order the checks run."""

    return [
        (
            finding.code,
            [
                (problem.subject, problem.detail)
                for problem in problems
                if problem.code == finding.code
            ],
        )
        for finding in summarise(problems)
    ]


def _summary(context: Context, out: TextIO, problems: list[MoneyProblem]) -> int:
    """Say which rule broke and how often, without printing every row."""

    counts = summarise(problems)
    verdict = int(ExitStatus.OK) if not problems else int(ExitStatus.UNUSABLE)
    if context.as_json:
        write_json(
            out,
            {
                "problems": len(problems),
                "codes": [{"code": row.code, "count": row.count} for row in counts],
            },
        )
        return verdict
    if not counts:
        out.write("every invoice, receipt and allocation agrees with the rules\n")
        return verdict
    out.write(table(("RULE", "FINDINGS"), [(row.code, str(row.count)) for row in counts]) + "\n")
    out.write(f"{len(problems)} problem(s) across {len(counts)} rule(s)\n")
    return verdict


def _check(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.list_codes:
        return _list_codes(context, out)
    problems = check_money(context.database)
    if args.codes:
        wanted = set(args.codes)
        unknown = sorted(wanted - set(MONEY_CODES))
        if unknown:
            raise ValidationError(
                f"money check: {', '.join(unknown)} is not a code the check reports; "
                "run `money check --codes` to see them"
            )
        problems = [problem for problem in problems if problem.code in wanted]
    if args.out is not None:
        return write_page(
            out,
            render_findings(_grouped(problems)),
            args.out,
            "wrote the findings",
            force=getattr(args, "force", False),
        )
    if args.summary:
        return _summary(context, out, problems)
    if context.as_json:
        write_json(
            out,
            {
                "problems": len(problems),
                "findings": [problem.to_payload() for problem in problems],
            },
        )
    elif not problems:
        out.write("every invoice, receipt and allocation agrees with the rules\n")
    else:
        rows = [[problem.code, problem.subject, problem.detail] for problem in problems]
        out.write(table(["PROBLEM", "SUBJECT", "DETAIL"], rows) + "\n")
        out.write(f"{len(problems)} problem(s)\n")
    return int(ExitStatus.OK) if not problems else int(ExitStatus.UNUSABLE)
