"""Carrier commands."""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    day_text,
    local_instant,
    money,
    table,
    utc_now,
    write_json,
)
from bayline.cli.render import detail_page, dump, emit, emit_line, with_facts
from bayline.domain.carrier_limits import LimitChange
from bayline.domain.carriers import Carrier
from bayline.domain.promises import Promise
from bayline.services.carriers import (
    CarrierAccount,
    carrier_account,
    carrier_outstanding,
    change_carrier_status,
    create_carrier,
    credit_limit_history,
    list_carriers,
    set_credit_limit,
    update_carrier,
)


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``carrier`` command group."""

    group = subparsers.add_parser("carrier", help="manage trucking companies")
    actions = group.add_subparsers(dest="carrier_command", metavar="ACTION")

    add = actions.add_parser("add", help="register a carrier")
    add.add_argument("--code", required=True)
    add.add_argument("--name", required=True)
    add.add_argument("--scac", default=None)
    add.add_argument("--email", default=None, dest="contact_email")
    add.set_defaults(handler=_add)

    listing = actions.add_parser("list", help="list every carrier")
    listing.set_defaults(handler=_list)

    show = actions.add_parser("show", help="one carrier's terms, bookings and balance")
    show.add_argument("--id", required=True, dest="carrier_id")
    show.add_argument("--as-of", default=None, dest="as_of")
    show.set_defaults(handler=_show)

    update = actions.add_parser("update", help="rename a carrier or change its billing address")
    update.add_argument("--id", required=True, dest="carrier_id")
    update.add_argument("--name", required=True)
    update.add_argument("--email", default=None, dest="contact_email")
    update.set_defaults(handler=_update)

    deactivate = actions.add_parser("deactivate", help="stop booking a carrier")
    deactivate.add_argument("--id", required=True, dest="carrier_id")
    deactivate.set_defaults(handler=_deactivate)

    limit = actions.add_parser("set-limit", help="set what the site will have outstanding")
    limit.add_argument("--id", required=True, dest="carrier_id")
    limit.add_argument("--limit", required=True, help="a money amount; 0 removes the limit")
    limit.set_defaults(handler=_set_limit)

    history = actions.add_parser("limits", help="the moves a carrier's credit limit went through")
    history.add_argument("--id", required=True, dest="carrier_id")
    history.set_defaults(handler=_limits)

    activate = actions.add_parser("activate", help="resume booking a carrier")
    activate.add_argument("--id", required=True, dest="carrier_id")
    activate.set_defaults(handler=_activate)


def _add(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    carrier = create_carrier(
        context.database,
        code=args.code,
        name=args.name,
        scac=args.scac,
        contact_email=args.contact_email,
        actor=context.actor,
    )
    return emit(
        out,
        as_json=context.as_json,
        data=payload(carrier),
        text=f"created carrier {carrier.code} ({carrier.id})\n",
    )


def _list(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    carriers = list_carriers(context.database)
    if context.as_json:
        return write_json(out, [payload(carrier) for carrier in carriers])
    rows = [
        (
            carrier.code,
            carrier.name,
            carrier.scac or "-",
            carrier.contact_email or "-",
            carrier.status,
            carrier.id,
        )
        for carrier in carriers
    ]
    out.write(table(("CODE", "NAME", "SCAC", "EMAIL", "STATUS", "ID"), rows) + "\n")
    return int(ExitStatus.OK)


def _room(room_cents: int | None) -> str:
    """The credit room as the page reads it, where no limit is not the same as no room."""

    if room_cents is None:
        return "- (no limit set)"
    if room_cents < 0:
        return f"{money(-room_cents)} past the limit"
    return f"{money(room_cents)} left"


def _limit_since(account: CarrierAccount, zone: str) -> str:
    """When the ceiling the page prints was decided, and which way it moved.

    A limit with no date beside it reads as if it had always been there. The history already
    keeps the move, so the page says the day it was taken and what it did.
    """

    moves = getattr(account, "limit_moves", ())
    if not moves:
        return (
            "-" if not getattr(account.carrier, "credit_limit_cents", 0) else "no change recorded"
        )
    latest = moves[0]
    return f"{day_text(latest.changed_at, zone)} ({latest.direction})"


def _promise_table(promises: list[Promise]) -> str:
    """The promises a carrier still has standing, as the desk reads them on a call."""

    return table(
        ("PROMISED", "INVOICE", "AMOUNT", "NOTE"),
        [
            (
                promise.promised_for.isoformat(),
                promise.invoice_id,
                money(promise.amount_cents),
                promise.note or "-",
            )
            for promise in promises
        ],
    )


def _show(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    as_of = local_instant(context, args.as_of) if args.as_of else utc_now()
    account = carrier_account(context.database, args.carrier_id, as_of=as_of)
    if context.as_json:
        data = with_facts(
            payload(account.carrier),
            {
                "contracts": [
                    {"id": contract.id, "code": contract.code, "standing": state}
                    for contract, state in account.contracts
                ],
                "upcoming": [
                    {
                        "id": appointment.id,
                        "window_start": appointment.window_start.isoformat(),
                        "window_end": appointment.window_end.isoformat(),
                        "kind": appointment.kind,
                        "status": appointment.status,
                    }
                    for appointment in account.upcoming
                ],
                "open_invoices": account.open_invoices,
                "outstanding_cents": account.outstanding_cents,
                "credit_room_cents": account.credit_room_cents,
                "promises": [
                    {
                        "id": promise.id,
                        "invoice_id": promise.invoice_id,
                        "amount_cents": promise.amount_cents,
                        "promised_for": promise.promised_for.isoformat(),
                        "note": promise.note,
                    }
                    for promise in account.open_promises
                ],
            },
        )
        return write_json(out, data)
    carrier = account.carrier
    lines = detail_page(
        f"carrier {carrier.code} ({carrier.id})",
        [
            ("name", carrier.name),
            ("status", carrier.status),
            ("scac", carrier.scac or "-"),
            ("contact", carrier.contact_email or "-"),
            ("bookings", f"{len(account.upcoming)} in the next 30 days"),
            ("invoices", f"{account.open_invoices} open, {money(account.outstanding_cents)} owed"),
            (
                "credit limit",
                "-" if not carrier.credit_limit_cents else money(carrier.credit_limit_cents),
            ),
            ("credit room", _room(account.credit_room_cents)),
            ("limit since", _limit_since(account, context.zone)),
        ],
    )
    if account.open_promises:
        lines.append("")
        lines.append(_promise_table(account.open_promises))
    if account.contracts:
        lines.append("")
        lines.append(
            table(
                ("CONTRACT", "FROM", "TO", "STANDING"),
                [
                    (
                        contract.code,
                        day_text(contract.effective_from, context.zone),
                        "-"
                        if contract.effective_to is None
                        else day_text(contract.effective_to, context.zone),
                        state,
                    )
                    for contract, state in account.contracts
                ],
            )
        )
    out.write("\n".join(lines) + "\n")
    return int(ExitStatus.OK)


def _update(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    carrier = update_carrier(
        context.database,
        args.carrier_id,
        name=args.name,
        contact_email=args.contact_email,
        actor=context.actor,
    )
    return _one(context, out, carrier)


def _deactivate(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    return _set_status(context, args, out, "inactive")


def _activate(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    return _set_status(context, args, out, "active")


def _set_status(context: Context, args: argparse.Namespace, out: TextIO, status: str) -> int:
    """Move a carrier between booking and not booking."""

    carrier = change_carrier_status(
        context.database, args.carrier_id, status=status, actor=context.actor
    )
    return _one(context, out, carrier)


def _limits(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Every move on one carrier's credit limit, newest first."""

    changes = credit_limit_history(context.database, args.carrier_id)
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "id": change.id,
                    "previous_cents": change.previous_cents,
                    "new_cents": change.new_cents,
                    "delta_cents": change.delta_cents,
                    "direction": change.direction,
                    "owed_cents": change.owed_cents,
                    "already_over": change.already_over,
                    "changed_at": change.changed_at.isoformat(),
                }
                for change in changes
            ],
        )
    if not changes:
        out.write("no limit has been set on this carrier\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CHANGED", "MOVE", "FROM", "TO", "DELTA", "OWED THEN"),
            [
                (
                    day_text(change.changed_at, context.zone),
                    change.direction,
                    _limit_text(change.previous_cents),
                    _limit_text(change.new_cents),
                    _delta_text(change.delta_cents),
                    _owed_text(change),
                )
                for change in changes
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)


def _owed_text(change: LimitChange) -> str:
    """What the account owed when the decision was taken, marked when it was already over."""

    if change.owed_cents is None:
        return "-"
    return f"{money(change.owed_cents)} over" if change.already_over else money(change.owed_cents)


def _limit_text(cents: int) -> str:
    """A limit as the history reads it, where zero means the ceiling was taken away."""

    return "none" if cents == 0 else money(cents)


def _delta_text(cents: int) -> str:
    """The move in money, signed, because a review reads the direction off the number."""

    if cents == 0:
        return "-"
    return f"+{money(cents)}" if cents > 0 else f"-{money(-cents)}"


def _one(context: Context, out: TextIO, carrier: Carrier) -> int:
    """Write one carrier, whatever just happened to it."""

    return emit_line(out, _line(carrier, context.as_json))


def _line(carrier: Carrier, as_json: bool) -> str:
    if as_json:
        return dump(payload(carrier))
    return f"carrier {carrier.code} is now {carrier.status}"


def payload(carrier: Carrier) -> dict[str, object]:
    """The JSON shape of a carrier."""

    return {
        "id": carrier.id,
        "code": carrier.code,
        "name": carrier.name,
        "scac": carrier.scac,
        "contact_email": carrier.contact_email,
        "status": carrier.status,
        "credit_limit_cents": carrier.credit_limit_cents,
    }


def _set_limit(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Set the credit limit one carrier is billed against."""

    carrier = set_credit_limit(
        context.database, args.carrier_id, limit=args.limit, actor=context.actor
    )
    if context.as_json:
        return write_json(
            out,
            {
                "id": carrier.id,
                "code": carrier.code,
                "credit_limit_cents": carrier.credit_limit_cents,
                "outstanding_cents": carrier_outstanding(context.database, carrier.id),
            },
        )
    if not carrier.credit_limit_cents:
        out.write(f"{carrier.code} has no credit limit\n")
        return int(ExitStatus.OK)
    out.write(
        f"{carrier.code} is limited to {money(carrier.credit_limit_cents)}; "
        f"{money(carrier_outstanding(context.database, carrier.id))} outstanding\n"
    )
    return int(ExitStatus.OK)
