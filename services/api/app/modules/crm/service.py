"""Customers of a company, and the contact with them (FR-CRM)."""

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any

from sqlalchemy import ColumnElement, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm.attributes import flag_modified

from app.core.access import Access, not_found
from app.core.action_log import Changes, changed, record
from app.core.actor import actor_var
from app.core.clock import local_today, utcnow
from app.core.db import broken_constraint
from app.core.errors import AppError, in_use, wrong
from app.core.fields import plain
from app.core.lists import ListQuery
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.core.parties import CONTACT_FIELDS, settled_tax
from app.core.versions import check_version
from app.modules.crm import inquiries, orders, quotations, repository
from app.modules.crm.managers import check_manager
from app.modules.crm.models import (
    Customer,
    CustomerAddress,
    CustomerContact,
    CustomerOrder,
    CustomerOrderLine,
    Interaction,
)
from app.modules.identity import service as identity

type Database = async_sessionmaker[AsyncSession]

_FIELDS = (
    "code",
    "name",
    "other_name",
    "status",
    "manager_id",
    "country",
    "tax_id",
    "branch_code",
    "phone",
    "email",
    "website",
    "currency",
    "language",
    "discount",
    "payment_days",
    "payment_from",
    "next_contact_on",
    "notes",
)
_ADDRESS_FIELDS = (
    "kind",
    "is_default",
    "recipient",
    "line1",
    "line2",
    "district",
    "province",
    "postcode",
    "country",
    "phone",
)
_INTERACTION_FIELDS = ("kind", "happened_at", "contact_name", "text")
_CLOCKS_DIFFER = timedelta(minutes=5)


@dataclass(frozen=True)
class CustomerView:
    customer: Customer
    manager_name: str | None
    addresses: Sequence[CustomerAddress] = ()
    contacts: Sequence[CustomerContact] = ()
    last_note: str | None = None

    @property
    def is_due(self) -> bool:
        day = self.customer.next_contact_on
        return day is not None and day <= local_today()


@dataclass(frozen=True)
class CustomerFilter:
    status: str | None = None
    manager_id: uuid.UUID | None = None
    due: bool = False  # the next contact is today or was before
    mine: bool = False  # also those that nobody looks after
    name: str | None = None  # just this one, in small or capital letters
    deleted: bool = False


# ---- customers


def _label(customer: Customer) -> str:
    return f"{customer.code} {customer.name}"


def _dicts(parts: Iterable[Any], fields: Sequence[str]) -> list[dict[str, Any]]:
    return [{name: getattr(part, name) for name in fields} for part in parts]


def _in_words(view: CustomerView) -> dict[str, Any]:
    """A customer as the action log shows it."""
    state = {name: getattr(view.customer, name) for name in _FIELDS}
    del state["manager_id"]
    if state["discount"] is not None:  # 0 as well
        state["discount"] = plain(state["discount"])
    state["next_contact_on"] = _day(state["next_contact_on"])

    def words(part: Mapping[str, Any]) -> str:
        shown = {name: value for name, value in part.items() if name not in ("kind", "is_default")}
        default = " *" if part.get("is_default") else ""
        kind = f"{part['kind']}{default}: " if "kind" in part else ""
        return kind + ", ".join(str(value) for value in shown.values() if value)

    addresses = [words(part) for part in _dicts(view.addresses, _ADDRESS_FIELDS)]
    contacts = [words(part) for part in _dicts(view.contacts, CONTACT_FIELDS)]
    return state | {
        "manager": view.manager_name,
        "addresses": "; ".join(addresses) or None,
        "contacts": "; ".join(contacts) or None,
    }


def _settled_addresses(addresses: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """With one default of each kind that is there (FR-CRM-11)."""
    settled = [dict(address) for address in addresses]
    for kind in {address["kind"] for address in settled}:
        same = [address for address in settled if address["kind"] == kind]
        chosen = [address for address in same if address["is_default"]]
        if len(chosen) > 1:
            raise wrong("addresses", "one_default")
        if not chosen:
            same[0]["is_default"] = True
    return settled


async def list_managers(database: Database) -> list[identity.MemberName]:
    """Members who look after customers, or can do so."""
    async with database.begin() as db:
        return await identity.member_names(db)


async def list_customers(
    database: Database, actor: Access, query: ListQuery, wanted: CustomerFilter
) -> tuple[list[CustomerView], int, bool]:
    conditions: list[ColumnElement[bool]] = [
        Customer.deleted_at.is_not(None) if wanted.deleted else Customer.deleted_at.is_(None)
    ]
    if wanted.status is not None:
        conditions.append(Customer.status == wanted.status)
    if wanted.manager_id is not None:
        conditions.append(Customer.manager_id == wanted.manager_id)
    if wanted.due:
        conditions.append(Customer.next_contact_on <= local_today())
    if wanted.mine and actor.membership_id is not None:
        conditions.append(
            or_(Customer.manager_id == actor.membership_id, Customer.manager_id.is_(None))
        )
    if wanted.name is not None:
        conditions.append(
            func.lower(Customer.name) == wanted.name.replace("\x00", "").strip().lower()
        )
    async with database.begin() as db:
        rows, total, more = await repository.list_customers(db, conditions, query)
        names = {member.id: member.name for member in await identity.member_names(db)}
    return (
        [CustomerView(c, names.get(c.manager_id or c.id), last_note=note) for c, note in rows],
        total,
        more,
    )


async def list_contacts(
    database: Database, query: ListQuery
) -> tuple[list[tuple[CustomerContact, Customer]], int, bool]:
    async with database.begin() as db:
        rows, total, more = await repository.list_contacts(db, query)
    return [(row[0], row[1]) for row in rows], total, more


async def get_customer(database: Database, customer_id: uuid.UUID) -> CustomerView:
    """Also a deleted one: its page says so (AC-COM-40)."""
    async with database.begin() as db:
        return await _customer(db, customer_id)


async def _customer(
    db: AsyncSession, customer_id: uuid.UUID, *, lock: bool = False
) -> CustomerView:
    customer = await repository.customer_by_id(db, customer_id, lock=lock)
    if customer is None:
        raise not_found()
    manager_id = customer.manager_id
    manager = await identity.member_name(db, manager_id) if manager_id else None
    return CustomerView(
        customer,
        manager.name if manager else None,
        await repository.parts_of(db, CustomerAddress, customer_id),
        await repository.parts_of(db, CustomerContact, customer_id),
    )


async def create_customer(
    database: Database, sent: Submission, values: dict[str, Any]
) -> CustomerView:
    addresses = _settled_addresses(values.pop("addresses"))
    contacts = values.pop("contacts")
    settled = settled_tax(values, values)
    settled["code"] = settled["code"] or await take_number(
        database, "customer", repository.customer_has_code
    )
    customer = Customer(**settled)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _customer(db, earlier)
            await check_manager(db, customer.manager_id)
            db.add(customer)
            await db.flush()
            await remember(db, sent, customer.id)
            await repository.replace_parts(db, CustomerAddress, customer.id, addresses)
            await repository.replace_parts(db, CustomerContact, customer.id, contacts)
            view = await _customer(db, customer.id)
            content = {k: (None, v) for k, v in _in_words(view).items() if v is not None}
            await record(db, "create", "customer", customer.id, _label(customer), content)
            return view
    except IntegrityError as error:
        raise _refusal(error) from None


async def _changeable(
    db: AsyncSession, customer_id: uuid.UUID, version: int | None = None
) -> CustomerView:
    view = await _customer(db, customer_id, lock=True)
    if view.customer.deleted_at is not None:
        raise AppError(409, "record_deleted", "error.record_deleted")
    if version is not None:
        await check_version(db, "customer", view.customer, version)
    return view


async def update_customer(
    database: Database, customer_id: uuid.UUID, version: int, values: dict[str, Any]
) -> CustomerView:
    """`values` has only what changes; `addresses` and `contacts` are all of them."""
    addresses, contacts = values.pop("addresses", None), values.pop("contacts", None)
    try:
        async with database.begin() as db:
            view = await _changeable(db, customer_id, version)
            customer, before = view.customer, _in_words(view)
            present = {name: getattr(customer, name) for name in _FIELDS}
            if "manager_id" in values:
                await check_manager(db, values["manager_id"], customer.manager_id)
            for name, value in settled_tax(present | values, values).items():
                setattr(customer, name, value)
            if addresses is not None:
                settled = _settled_addresses(addresses)
                if settled != _dicts(view.addresses, _ADDRESS_FIELDS):
                    await repository.replace_parts(db, CustomerAddress, customer_id, settled)
                    flag_modified(customer, "name")  # raises the version: they belong to it
            if contacts is not None and contacts != _dicts(view.contacts, CONTACT_FIELDS):
                await repository.replace_parts(db, CustomerContact, customer_id, contacts)
                flag_modified(customer, "name")
            await db.flush()
            view = await _customer(db, customer_id)
            if differences := changed(before, _in_words(view)):
                await record(db, "update", "customer", customer_id, _label(customer), differences)
            return view
    except IntegrityError as error:
        raise _refusal(error) from None


async def delete_customer(database: Database, customer_id: uuid.UUID, version: int) -> None:
    async with database.begin() as db:
        customer = (await _changeable(db, customer_id, version)).customer
        users = await inquiries.users_of_customer(db, customer_id)
        users += await quotations.users_of_customer(db, customer_id)
        if users := users + await orders.users_of_customer(db, customer_id):
            raise in_use(users)
        customer.deleted_at = func.now()
        await record(db, "delete", "customer", customer_id, _label(customer))


async def restore_customer(
    database: Database, customer_id: uuid.UUID, version: int
) -> CustomerView:
    async with database.begin() as db:
        view = await _customer(db, customer_id, lock=True)
        await check_version(db, "customer", view.customer, version)
        if view.customer.deleted_at is not None:
            view.customer.deleted_at = None
            await record(db, "restore", "customer", customer_id, _label(view.customer))
        return view


def _refusal(error: IntegrityError) -> Exception:
    match broken_constraint(error):
        case "uq_customer_tenant_id_code":
            return AppError(409, "number_taken", "error.number_taken", ["code"])
        case "fk_customer_tenant_id_manager_id":  # removed in this moment
            return wrong("manager_id")
        case _:
            return error


# ---- interactions; each answer has the customer, whose dates change with them


class _LeftAlone(Enum):
    ONE = 1


LEFT_ALONE = _LeftAlone.ONE


async def get_interaction(database: Database, interaction_id: uuid.UUID) -> Interaction:
    async with database.begin() as db:
        found = await repository.interaction_by_id(db, interaction_id)
    if found is None:
        raise not_found()
    return found


async def list_interactions(
    database: Database, customer_id: uuid.UUID, query: ListQuery
) -> tuple[list[Interaction], int, bool]:
    async with database.begin() as db:
        if await repository.customer_by_id(db, customer_id) is None:
            raise not_found()
        return await repository.list_interactions(db, customer_id, query)


def _check_moment(at: datetime) -> None:
    if at > utcnow() + _CLOCKS_DIFFER:
        raise wrong("happened_at", "in_future")


def _logged(interaction: Interaction) -> dict[str, Any]:
    state = {name: getattr(interaction, name) for name in _INTERACTION_FIELDS}
    return state | {"happened_at": interaction.happened_at.isoformat()}


async def _set_last_contact(db: AsyncSession, customer: Customer) -> None:
    """Without another version: somebody who edits the customer meanwhile has no conflict."""
    await db.flush()
    newest = await repository.last_contact(db, customer.id)
    if newest != customer.last_contact_at:
        await repository.set_last_contact(db, customer.id, newest)


async def _record_next(
    db: AsyncSession, customer: Customer, status: str | None, next_on: date | None | _LeftAlone
) -> None:
    """What comes after a new interaction is a change of the customer."""
    before = {"status": customer.status, "next_contact_on": _day(customer.next_contact_on)}
    if status is not None:
        customer.status = status
    planned = customer.next_contact_on
    if not isinstance(next_on, _LeftAlone):
        customer.next_contact_on = next_on
    elif planned is not None and planned <= local_today():
        customer.next_contact_on = None  # this was it
    after = {"status": customer.status, "next_contact_on": _day(customer.next_contact_on)}
    if differences := changed(before, after):
        await record(db, "update", "customer", customer.id, _label(customer), differences)


def _day(day: date | None) -> str | None:
    return day.isoformat() if day else None


async def create_interaction(
    database: Database, customer_id: uuid.UUID, sent: Submission, values: dict[str, Any]
) -> CustomerView:
    """`values` has `next_contact_on` and `status` only if they are to be set."""
    next_on = values.pop("next_contact_on", LEFT_ALONE)
    status = values.pop("status", None)
    values["happened_at"] = values.get("happened_at") or utcnow()
    _check_moment(values["happened_at"])
    actor = actor_var.get()
    async with database.begin() as db:
        if (earlier := await earlier_result(db, sent)) is not None:
            found = await repository.interaction_by_id(db, earlier)
            return await _customer(db, found.customer_id if found else customer_id)
        customer = (await _changeable(db, customer_id)).customer
        interaction = Interaction(
            **values, customer_id=customer_id, author_kind=actor.kind, author_name=actor.name
        )
        db.add(interaction)
        await db.flush()
        await remember(db, sent, interaction.id)
        await _set_last_contact(db, customer)
        content: Changes = {k: (None, v) for k, v in _logged(interaction).items() if v is not None}
        name = _label(customer)
        await record(db, "create", "interaction", interaction.id, name, content)
        await _record_next(db, customer, status, next_on)
        return await _customer(db, customer_id)


async def _own_interaction(
    db: AsyncSession, interaction_id: uuid.UUID, version: int
) -> tuple[Interaction, Customer]:
    """The customer is locked first, as everywhere."""
    found = await repository.interaction_by_id(db, interaction_id)
    if found is None:
        raise not_found()
    customer = (await _changeable(db, found.customer_id)).customer
    current = await repository.interaction_by_id(db, interaction_id, lock=True)
    if current is None:  # deleted while this request waited
        raise not_found()
    await check_version(db, "interaction", current, version)
    return current, customer


async def update_interaction(
    database: Database, interaction_id: uuid.UUID, version: int, values: dict[str, Any]
) -> CustomerView:
    if "happened_at" in values:
        _check_moment(values["happened_at"])
    async with database.begin() as db:
        interaction, customer = await _own_interaction(db, interaction_id, version)
        before = _logged(interaction)
        for name, value in values.items():
            setattr(interaction, name, value)
        await _set_last_contact(db, customer)
        if differences := changed(before, _logged(interaction)):
            name = _label(customer)
            await record(db, "update", "interaction", interaction_id, name, differences)
        return await _customer(db, customer.id)


async def delete_interaction(
    database: Database, interaction_id: uuid.UUID, version: int
) -> CustomerView:
    async with database.begin() as db:
        interaction, customer = await _own_interaction(db, interaction_id, version)
        await db.delete(interaction)
        await _set_last_contact(db, customer)
        await record(db, "delete", "interaction", interaction_id, _label(customer))
        return await _customer(db, customer.id)


async def users_of_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    """For the items, which must not disappear below us."""
    users = await inquiries.users_of_item(db, item_id)
    users += await quotations.users_of_item(db, item_id)
    return users + await orders.users_of_item(db, item_id)


async def users_of_unit(db: AsyncSession, unit_id: uuid.UUID) -> tuple[list[str], list[str]]:
    """(present, deleted) records about something that is no item yet."""
    asked, asked_deleted = await inquiries.users_of_unit(db, unit_id)
    offered, offered_deleted = await quotations.users_of_unit(db, unit_id)
    ordered, ordered_deleted = await orders.users_of_unit(db, unit_id)
    return asked + offered + ordered, asked_deleted + offered_deleted + ordered_deleted


# For the bookings, which come earlier and know only the IDs of orders.
follow_goods = orders.follow_goods
follow_item = orders.follow_item
names_of_orders = orders.names_of
ask_before_undoing = orders.ask_before_undoing
# For the shipments, which may also join these tables.
to_ship = orders.to_ship
need_of = orders.need_of
add_shipped = orders.add_shipped
sides_of = orders.sides_of
OrderView = orders.OrderView
# For feedback.
take_order_number = orders.take_order_number
replacement = orders.replacement
close_order = orders.close
open_order_again = orders.open_again
quoted = orders.quoted
check_responsible = check_manager
__all__ = ["Customer", "CustomerOrder", "CustomerOrderLine"]
