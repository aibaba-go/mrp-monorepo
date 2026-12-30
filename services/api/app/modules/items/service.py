"""Items, groups and units of a company (FR-ITM).

The database finds a number, barcode, group or unit that is taken or in use, also when two people
save at the same moment. Only then `_refusal` looks up which record it is, to say so.
"""

import uuid
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm.attributes import flag_modified

from app.core.access import Access, not_found
from app.core.action_log import Changes, changed, record
from app.core.db import broken_constraint
from app.core.errors import AppError, in_use, wrong
from app.core.fields import plain
from app.core.lists import ListQuery
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.core.versions import check_version
from app.domain.items import check_digit_fits, irrelevant, may_become
from app.modules.items import repository
from app.modules.items.models import Item, ItemGroup, Unit, UnitConversion

type Database = async_sessionmaker[AsyncSession]

# Of every module that uses items: names the records that keep one from being deleted.
type UsersOf = Callable[[AsyncSession, uuid.UUID], Awaitable[list[str]]]
_users_of: dict[str, UsersOf] = {}
# The same for units that are used without an item: (records, deleted records).
type UsersOfUnit = Callable[[AsyncSession, uuid.UUID], Awaitable[tuple[list[str], list[str]]]]
_users_of_unit: dict[str, UsersOfUnit] = {}


def ask_before_deleting(
    module: str, users_of: UsersOf, users_of_unit: UsersOfUnit | None = None
) -> None:
    """Later modules are not known here; `main.py` introduces them (DES-001 §3.2)."""
    _users_of[module] = users_of
    if users_of_unit is not None:
        _users_of_unit[module] = users_of_unit


# Of the module that keeps goods: names those of an item that are there.
_goods_of: list[UsersOf] = []


def ask_before_not_stocking(goods_of: UsersOf) -> None:
    _goods_of[:] = [goods_of]


# Of the module that expects goods: names what is still to come, which would not fit any more.
_coming: list[UsersOf] = []


def ask_before_stocking_or_not(coming_for: UsersOf) -> None:
    _coming[:] = [coming_for]


# Told when an item begins or ends to be kept in stock.
type Told = Callable[[AsyncSession, uuid.UUID], Awaitable[None]]
_stocking: list[Told] = []


def tell_about_stocking(told: Told) -> None:
    _stocking[:] = [told]


# Other modules may join `Item` and `Unit` in their lists. All else goes through functions here.

FIRST_UNITS = ("pcs", "kg", "l", "m2")
FIRST_GROUP = ("GEN", "General")  # no number of the series, so that nobody meets it twice

_FIELDS = (
    "code",
    "name",
    "group_id",
    "unit_id",
    "source",
    "state",
    "is_stocked",
    "is_sellable",
    "selling_price",
    "reorder_point",
    "min_production_quantity",
    "separate_order",
    "barcode",
    "notes",
)


@dataclass(frozen=True)
class ItemView:
    item: Item
    group: ItemGroup
    unit_name: str


@dataclass(frozen=True)
class ItemFilter:
    group_id: uuid.UUID | None = None
    source: str | None = None
    is_sellable: bool | None = None
    state: str | None = None
    deleted: bool = False
    is_stocked: bool | None = None


async def set_up_company(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """What a new company starts with (AC-ITM-14); `db` is the transaction that creates it."""
    await repository.add_first_records(db, tenant_id, FIRST_UNITS, FIRST_GROUP)


# ---- items


def may_see_prices(actor: Access) -> bool:
    return "prices:read" in actor.permissions


def _label(item: Item) -> str:
    return f"{item.code} {item.name}"


def _logged(value: Any) -> Any:
    return plain(value) if isinstance(value, Decimal) else value


def _state(view: ItemView) -> dict[str, Any]:
    """An item as the action log shows it."""
    state = {name: _logged(getattr(view.item, name)) for name in _FIELDS}
    del state["group_id"], state["unit_id"]
    return state | {"group": f"{view.group.code} {view.group.name}", "unit": view.unit_name}


def _without_prices(changes: Changes) -> Changes:
    """The log tells that a price has changed, but not from what to what (BR-GEN-016)."""
    return {name: None if name == "selling_price" else both for name, both in changes.items()}


async def list_items(
    database: Database, actor: Access, query: ListQuery, wanted: ItemFilter
) -> tuple[list[ItemView], int, bool]:
    conditions: list[ColumnElement[bool]] = [
        Item.deleted_at.is_not(None) if wanted.deleted else Item.deleted_at.is_(None)
    ]
    if wanted.group_id is not None:
        conditions.append(Item.group_id == wanted.group_id)
    if wanted.source is not None:
        conditions.append(Item.source == wanted.source)
    if wanted.is_sellable is not None:
        conditions.append(Item.is_sellable == wanted.is_sellable)
    if wanted.is_stocked is not None:
        conditions.append(Item.is_stocked == wanted.is_stocked)
    if wanted.state is not None:
        conditions.append(Item.state == wanted.state)
    async with database.begin() as db:
        rows, total, more = await repository.list_items(
            db, conditions, query, prices=may_see_prices(actor)
        )
    return [ItemView(*row) for row in rows], total, more


async def get_item(database: Database, item_id: uuid.UUID) -> ItemView:
    """Also a deleted one: its page says so (AC-COM-40)."""
    async with database.begin() as db:
        return await _item(db, item_id)


async def find_item(db: AsyncSession, item_id: uuid.UUID, *, lock: bool = False) -> Item | None:
    """For other modules, in their transaction; also a deleted one."""
    row = await repository.item_by_id(db, item_id, lock=lock)
    return row[0] if row else None


async def present_items(db: AsyncSession, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, Item]:
    """By ID, without deleted ones; to read."""
    found = await repository.items_where(
        db, Item.id.in_(ids), Item.deleted_at.is_(None), limit=len(ids)
    )
    return {item.id: item for item in found}


async def hold_items(db: AsyncSession, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, Item]:
    """By ID, also deleted ones; nobody changes or deletes them until the end of the
    transaction. Any number of transactions can hold an item at once."""
    return {item.id: item for item in await repository.hold_items(db, ids)}


async def items_called(db: AsyncSession, text: str) -> Sequence[Item]:
    """Those that are not deleted with this number, or else with this name; at most two."""
    present = Item.deleted_at.is_(None)
    by_code = await repository.items_where(db, Item.code == text, present, limit=1)
    return by_code or await repository.items_where(
        db, func.lower(Item.name) == text.lower(), present, limit=2
    )


async def items_by_text(db: AsyncSession, texts: Collection[str]) -> dict[str, list[Item]]:
    """`items_called` for many texts at once."""
    wanted = {text for text in texts if text}
    names = {text.lower() for text in wanted}
    same = Item.code.in_(wanted) | func.lower(Item.name).in_(names)
    found = await repository.items_where(db, same, Item.deleted_at.is_(None), limit=20_000)
    by_code = {item.code: [item] for item in found}
    by_name: dict[str, list[Item]] = {}
    for item in found:
        by_name.setdefault(item.name.lower(), []).append(item)
    return {text: by_code.get(text) or by_name.get(text.lower(), []) for text in texts}


async def names_of_units(
    db: AsyncSession, ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, list[str]]:
    """By ID: the name of the unit, then those of its conversions."""
    names = {u.id: [u.name, *(c.name for c in cs)] for u, cs in await repository.list_units(db)}
    return {unit_id: names[unit_id] for unit_id in ids}


async def _item(db: AsyncSession, item_id: uuid.UUID, *, lock: bool = False) -> ItemView:
    row = await repository.item_by_id(db, item_id, lock=lock)
    if row is None:
        raise not_found()
    return ItemView(*row)


def _check(actor: Access, sent: Mapping[str, Any]) -> None:
    if "selling_price" in sent and "prices:update" not in actor.permissions:
        raise AppError(403, "forbidden", "error.forbidden")
    barcode = sent.get("barcode")
    if barcode and not check_digit_fits(barcode):
        raise wrong("barcode", "barcode_check_digit")


def _settled(item: Mapping[str, Any], sent: Mapping[str, Any]) -> dict[str, Any]:
    """Without what has no meaning for such an item. Somebody who asks for just that hears it:
    another person may have changed what kind of item it is."""
    empty = irrelevant(item)
    for name in empty:
        if sent.get(name) is not None and sent[name] is not False:
            raise wrong(name, "not_applicable")
    return {**item, **empty}


async def create_item(
    database: Database, actor: Access, sent: Submission, values: dict[str, Any]
) -> ItemView:
    _check(actor, values)
    code = values.get("code") or await take_number(database, "item", repository.item_has_code)
    item = Item(**_settled(values | {"code": code}, values))
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _item(db, earlier)
            db.add(item)
            await db.flush()
            await remember(db, sent, item.id)
            view = await _item(db, item.id)
            content = {k: (None, v) for k, v in _state(view).items() if v is not None}
            await record(db, "create", "item", item.id, _label(item), _without_prices(content))
            return view
    except IntegrityError as error:
        raise await _refusal(database, error, item.barcode) from None


async def _changeable(db: AsyncSession, item_id: uuid.UUID, version: int) -> ItemView:
    view = await _item(db, item_id, lock=True)
    if view.item.deleted_at is not None:
        raise AppError(409, "record_deleted", "error.record_deleted")
    await check_version(db, "item", view.item, version)
    return view


async def update_item(
    database: Database, actor: Access, item_id: uuid.UUID, version: int, values: dict[str, Any]
) -> ItemView:
    """`values` has only what changes."""
    _check(actor, values)
    try:
        async with database.begin() as db:
            view = await _changeable(db, item_id, version)
            item, before = view.item, _state(view)
            if not may_become(item.state, values.get("state", item.state)):
                raise AppError(409, "item_not_draft", "error.item_not_draft", ["state"])
            if values.get("is_stocked", item.is_stocked) != item.is_stocked:
                if coming := [name for of in _coming for name in await of(db, item_id)]:
                    raise in_use(coming)
            if item.is_stocked and values.get("is_stocked") is False:
                # The row is locked: nothing comes into stock meanwhile.
                if goods := [name for of in _goods_of for name in await of(db, item_id)]:
                    raise in_use(goods)
            present = {name: getattr(item, name) for name in _FIELDS}
            for name, value in _settled(present | values, values).items():
                setattr(item, name, value)
            await db.flush()
            if item.is_stocked != present["is_stocked"]:
                for told in _stocking:
                    await told(db, item_id)
            view = await _item(db, item_id)
            if differences := changed(before, _state(view)):
                action = "status" if "state" in differences else "update"
                hidden = _without_prices(differences)
                await record(db, action, "item", item.id, _label(item), hidden)
            return view
    except IntegrityError as error:
        raise await _refusal(database, error, values.get("barcode")) from None


async def delete_item(database: Database, item_id: uuid.UUID, version: int) -> None:
    async with database.begin() as db:
        item = (await _changeable(db, item_id, version)).item
        # The row is locked: nobody begins to use the item meanwhile.
        if users := [
            name for users_of in _users_of.values() for name in await users_of(db, item_id)
        ]:
            raise in_use(users)
        item.deleted_at = func.now()
        await record(db, "delete", "item", item_id, _label(item))


async def restore_item(database: Database, item_id: uuid.UUID, version: int) -> ItemView:
    barcode = None
    try:
        async with database.begin() as db:
            view = await _item(db, item_id, lock=True)
            await check_version(db, "item", view.item, version)
            if view.item.deleted_at is not None:
                barcode = view.item.barcode
                view.item.deleted_at = None
                await record(db, "restore", "item", item_id, _label(view.item))
            return view
    except IntegrityError as error:
        raise await _refusal(database, error, barcode) from None


async def _refusal(
    database: Database, error: IntegrityError, barcode: str | None = None
) -> Exception:
    match broken_constraint(error):
        case "uq_item_tenant_id_code" | "uq_item_group_tenant_id_code":
            return AppError(409, "number_taken", "error.number_taken", ["code"])
        case "uq_item_tenant_id_barcode":
            async with database.begin() as db:
                same = (Item.barcode == barcode, Item.deleted_at.is_(None))
                others = await repository.items_where(db, *same, limit=1)
            details = {"item": _label(others[0]) if others else ""}
            return AppError(409, "barcode_taken", "error.barcode_taken", ["barcode"], details)
        case "fk_item_tenant_id_group_id":
            return wrong("group_id")
        case "fk_item_tenant_id_unit_id":
            return wrong("unit_id")
        case str(name) if name.endswith("_item_id_unit_id"):  # of whichever table uses the item
            return AppError(409, "unit_in_use", "error.unit_in_use", ["unit_id"])
        case str(name) if name.endswith("_unit_id_sub_unit"):
            return AppError(409, "conversion_in_use", "error.conversion_in_use", ["conversions"])
        case "uq_unit_tenant_id_name":
            return AppError(409, "name_taken", "error.name_taken", ["name"])
        case _:
            return error


async def _still_used(
    database: Database, condition: ColumnElement[bool], unit_id: uuid.UUID | None = None
) -> AppError:
    """A deleted item counts as well: without its group and unit it could not be restored."""
    async with database.begin() as db:
        users = await repository.items_where(db, condition, limit=11)
        present = [_label(item) for item in users if item.deleted_at is None]
        deleted = [_label(item) for item in users if item.deleted_at is not None]
        if unit_id is not None:
            for users_of in _users_of_unit.values():
                more, more_deleted = await users_of(db, unit_id)
                present, deleted = present + more, deleted + more_deleted
    if not present and not deleted:  # not any more
        return AppError(409, "conflict", "error.conflict")
    return in_use(present or deleted, only_deleted=not present)


# ---- groups


async def list_groups(database: Database) -> Sequence[ItemGroup]:
    async with database.begin() as db:
        return await repository.list_groups(db)


async def create_group(
    database: Database, sent: Submission, name: str, code: str | None
) -> ItemGroup:
    code = code or await take_number(database, "item_group", repository.group_has_code)
    group = ItemGroup(name=name, code=code)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                found = await repository.group_by_id(db, earlier)
                if found is None:  # deleted since
                    raise not_found()
                return found
            db.add(group)
            await db.flush()
            await remember(db, sent, group.id)
            content = {"code": (None, group.code), "name": (None, group.name)}
            await record(db, "create", "item_group", group.id, group.name, content)
            return group
    except IntegrityError as error:
        raise await _refusal(database, error) from None


async def _group(db: AsyncSession, group_id: uuid.UUID, version: int) -> ItemGroup:
    group = await repository.group_by_id(db, group_id, lock=True)
    if group is None:
        raise not_found()
    await check_version(db, "item_group", group, version)
    return group


async def update_group(
    database: Database, group_id: uuid.UUID, version: int, values: dict[str, Any]
) -> ItemGroup:
    try:
        async with database.begin() as db:
            group = await _group(db, group_id, version)
            before = {name: getattr(group, name) for name in values}
            for name, value in values.items():
                setattr(group, name, value)
            if differences := changed(before, values):
                await record(db, "update", "item_group", group.id, group.name, differences)
            return group
    except IntegrityError as error:
        raise await _refusal(database, error) from None


async def delete_group(database: Database, group_id: uuid.UUID, version: int) -> None:
    try:
        async with database.begin() as db:
            group = await _group(db, group_id, version)
            await db.delete(group)
            await record(db, "delete", "item_group", group_id, group.name)
    except IntegrityError:
        raise await _still_used(database, Item.group_id == group_id) from None


# ---- units


@dataclass(frozen=True)
class UnitView:
    unit: Unit
    conversions: Sequence[UnitConversion]


type Conversions = Mapping[str, Decimal]  # name: how many of them are 1 of the unit


async def list_units(database: Database) -> list[UnitView]:
    async with database.begin() as db:
        return [UnitView(*found) for found in await repository.list_units(db)]


async def _unit(db: AsyncSession, unit_id: uuid.UUID, version: int | None = None) -> UnitView:
    """Locked and checked with a version, to change it."""
    found = await repository.unit_by_id(db, unit_id, lock=version is not None)
    if found is None:
        raise not_found()
    if version is not None:
        await check_version(db, "unit", found[0], version)
    return UnitView(*found)


def _in_words(view: UnitView) -> dict[str, Any]:
    conversions = [f"{plain(c.quantity)} {c.name}" for c in view.conversions]
    return {"name": view.unit.name, "conversions": ", ".join(conversions) or None}


def _check_conversions(unit: str, conversions: Sequence[tuple[str, Decimal]]) -> Conversions:
    names = [unit, *(name for name, _ in conversions)]
    if len(set(names)) < len(names):
        raise wrong("conversions", "conversion_twice")
    return dict(conversions)


async def create_unit(
    database: Database, sent: Submission, name: str, conversions: Sequence[tuple[str, Decimal]]
) -> UnitView:
    checked = _check_conversions(name, conversions)
    unit = Unit(name=name)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _unit(db, earlier)
            db.add(unit)
            await db.flush()
            await remember(db, sent, unit.id)
            db.add_all(
                UnitConversion(unit_id=unit.id, name=n, quantity=q) for n, q in checked.items()
            )
            await db.flush()
            view = await _unit(db, unit.id)
            content = {k: (None, v) for k, v in _in_words(view).items() if v is not None}
            await record(db, "create", "unit", unit.id, unit.name, content)
            return view
    except IntegrityError as error:
        raise await _refusal(database, error) from None


async def update_unit(
    database: Database,
    unit_id: uuid.UUID,
    version: int,
    name: str | None,
    conversions: Sequence[tuple[str, Decimal]] | None,
) -> UnitView:
    """`conversions` are all of them: one that is missing is removed."""
    try:
        async with database.begin() as db:
            view = await _unit(db, unit_id, version)
            unit, before = view.unit, _in_words(view)
            present = {c.name: c for c in view.conversions}
            if conversions is None:
                conversions = [(c.name, c.quantity) for c in view.conversions]
            unit.name = name or unit.name
            wanted = _check_conversions(unit.name, conversions)
            for gone in present.keys() - wanted.keys():
                await db.delete(present[gone])
            for new, quantity in wanted.items():
                if new in present:
                    present[new].quantity = quantity
                else:
                    db.add(UnitConversion(unit_id=unit_id, name=new, quantity=quantity))
            await db.flush()
            view = await _unit(db, unit_id)
            if differences := changed(before, _in_words(view)):
                if "name" not in differences:
                    flag_modified(unit, "name")  # raises the version: they belong to the unit
                await record(db, "update", "unit", unit_id, unit.name, differences)
            return view
    except IntegrityError as error:
        raise await _refusal(database, error) from None


async def delete_unit(database: Database, unit_id: uuid.UUID, version: int) -> None:
    try:
        async with database.begin() as db:
            unit = (await _unit(db, unit_id, version)).unit
            await db.delete(unit)
            await record(db, "delete", "unit", unit_id, unit.name)
    except IntegrityError:
        raise await _still_used(database, Item.unit_id == unit_id, unit_id) from None
