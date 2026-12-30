"""Contract commands."""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import contract_quote
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    day_text,
    local_instant,
    money,
    non_negative_int,
    table,
    validation_failure,
    write_json,
)
from bayline.cli.parsing import cents, positive_int
from bayline.cli.render import detail_page, emit, with_facts
from bayline.domain.contracts import Contract, ContractTier
from bayline.services.contracts import (
    activate_contract,
    contract_terms,
    create_contract,
    list_contracts,
    void_contract,
)


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``contract`` command group."""

    group = subparsers.add_parser("contract", help="manage carrier detention terms")
    actions = group.add_subparsers(dest="contract_command", metavar="ACTION")

    add = actions.add_parser("add", help="draft a contract for one carrier at one facility")
    add.add_argument("--facility", required=True, dest="facility_id")
    add.add_argument("--carrier", required=True, dest="carrier_id")
    add.add_argument("--code", required=True)
    add.add_argument("--from", required=True, dest="effective_from")
    add.add_argument("--to", default=None, dest="effective_to")
    add.add_argument("--free-minutes", required=True, type=non_negative_int)
    add.add_argument("--per-diem", required=True, type=cents, help="rate per increment, e.g. 50.00")
    add.add_argument("--increment-minutes", required=True, type=positive_int)
    add.add_argument("--max-per-diem", default=None, type=cents)
    add.add_argument(
        "--tier",
        action="append",
        default=[],
        metavar="AFTER_MINUTES:RATE",
        help="escalation tier, repeatable, e.g. 2880:75.00",
    )
    add.set_defaults(handler=_add)

    listing = actions.add_parser("list", help="list contracts at a facility")
    listing.add_argument("--facility", required=True, dest="facility_id")
    listing.add_argument("--carrier", default=None, dest="carrier_id")
    listing.set_defaults(handler=_list)

    show = actions.add_parser("show", help="read one contract's terms and where it stands")
    show.add_argument("--id", required=True, dest="contract_id")
    show.set_defaults(handler=_show)

    contract_quote.register(actions)

    activate = actions.add_parser("activate", help="make a draft contract billable")
    activate.add_argument("--id", required=True, dest="contract_id")
    activate.set_defaults(handler=_activate)

    void = actions.add_parser("void", help="withdraw a contract from billing")
    void.add_argument("--id", required=True, dest="contract_id")
    void.set_defaults(handler=_void)


def _add(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    tiers = tuple(_tier(text) for text in args.tier)
    contract = create_contract(
        context.database,
        facility_id=args.facility_id,
        carrier_id=args.carrier_id,
        code=args.code,
        effective_from=local_instant(context, args.effective_from),
        effective_to=(
            None if args.effective_to is None else local_instant(context, args.effective_to)
        ),
        free_minutes=args.free_minutes,
        per_diem_rate_cents=args.per_diem,
        per_diem_increment_minutes=args.increment_minutes,
        max_per_diem_cents=args.max_per_diem,
        tiers=tiers,
        actor=context.actor,
    )
    return emit(
        out,
        as_json=context.as_json,
        data=payload(contract),
        text=f"drafted contract {contract.code} ({contract.id})\n",
    )


def _list(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    contracts = list_contracts(context.database, args.facility_id, carrier_id=args.carrier_id)
    if context.as_json:
        return write_json(out, [payload(contract) for contract in contracts])
    rows = [
        (
            contract.code,
            contract.status,
            day_text(contract.effective_from, context.zone),
            "-" if contract.effective_to is None else day_text(contract.effective_to, context.zone),
            str(contract.free_minutes),
            money(contract.per_diem_rate_cents),
            contract.id,
        )
        for contract in contracts
    ]
    out.write(table(("CODE", "STATUS", "FROM", "TO", "FREE", "RATE", "ID"), rows) + "\n")
    return int(ExitStatus.OK)


def _rate(contract: Contract) -> str:
    rate = money(contract.per_diem_rate_cents)
    return f"{rate} per {contract.per_diem_increment_minutes} minutes"


def _range(contract: Contract, zone: str) -> str:
    """The contract's own dates, read in the site's clock rather than in UTC."""

    until = "open" if contract.effective_to is None else day_text(contract.effective_to, zone)
    return f"{day_text(contract.effective_from, zone)} to {until}"


def _show(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    view = contract_terms(context.database, args.contract_id)
    contract = view.contract
    if context.as_json:
        data = with_facts(
            payload(contract),
            {
                "facility_code": view.facility_code,
                "carrier_code": view.carrier_code,
                "standing": view.standing,
            },
        )
        return write_json(out, data)
    facts = (
        ("status", contract.status),
        ("standing", view.standing),
        ("facility", view.facility_code),
        ("carrier", view.carrier_code),
        ("effective", _range(contract, context.zone)),
        ("free time", f"{contract.free_minutes} minutes"),
        ("rate", _rate(contract)),
        (
            "cap",
            "-" if contract.max_per_diem_cents is None else money(contract.max_per_diem_cents),
        ),
    )
    lines = detail_page(f"contract {contract.code} ({contract.id})", facts)
    if contract.tiers:
        lines.append("")
        lines.append(
            table(
                ("AFTER (MIN)", "RATE"),
                [(str(tier.after_minutes), money(tier.rate_cents)) for tier in contract.tiers],
            )
        )
    out.write("\n".join(lines) + "\n")
    return int(ExitStatus.OK)


def _activate(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    contract = activate_contract(context.database, args.contract_id, actor=context.actor)
    out.write(f"contract {contract.code} is now {contract.status}\n")
    return int(ExitStatus.OK)


def _void(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    contract = void_contract(context.database, args.contract_id, actor=context.actor)
    out.write(f"contract {contract.code} is now {contract.status}\n")
    return int(ExitStatus.OK)


def _tier(text: str) -> ContractTier:
    minutes, separator, rate = text.partition(":")
    if not separator:
        raise validation_failure("tier", "must look like AFTER_MINUTES:RATE")
    return ContractTier(
        after_minutes=non_negative_int(minutes.strip()), rate_cents=cents(rate.strip())
    )


def payload(contract: Contract) -> dict[str, object]:
    """The JSON shape of a contract."""

    return {
        "id": contract.id,
        "facility_id": contract.facility_id,
        "carrier_id": contract.carrier_id,
        "code": contract.code,
        "status": contract.status,
        "effective_from": contract.effective_from.isoformat(),
        "effective_to": None
        if contract.effective_to is None
        else contract.effective_to.isoformat(),
        "free_minutes": contract.free_minutes,
        "per_diem_rate_cents": contract.per_diem_rate_cents,
        "per_diem_increment_minutes": contract.per_diem_increment_minutes,
        "max_per_diem_cents": contract.max_per_diem_cents,
        "tiers": [
            {"after_minutes": tier.after_minutes, "rate_cents": tier.rate_cents}
            for tier in contract.tiers
        ],
    }
