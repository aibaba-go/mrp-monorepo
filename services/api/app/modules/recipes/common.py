"""What BOMs and routings have in common."""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Row, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import Access, not_found
from app.core.action_log import Changes, changed, record
from app.core.actor import actor_var
from app.core.db import broken_constraint
from app.core.errors import AppError, wrong
from app.core.permissions import RecordKind
from app.core.versions import check_version
from app.modules.items import service as items
from app.modules.items.service import Item
from app.modules.recipes import repository
from app.modules.recipes.models import Bom, RecipeVersion, Routing

type Database = async_sessionmaker[AsyncSession]
type Recipe = Bom | Routing

HEAD = ("code", "name", "notes")


def may_see_costs(actor: Access) -> bool:
    return "costs:read" in actor.permissions


def kind_of(recipe: Recipe) -> RecordKind:
    return "bom" if isinstance(recipe, Bom) else "routing"


def label(recipe: Recipe, item: Item) -> str:
    return f"{recipe.code} {recipe.name or item.name}"


async def product(db: AsyncSession, item_id: uuid.UUID) -> Item:
    """Of a new BOM or routing; nobody deletes it until the end of the transaction."""
    item = (await items.hold_items(db, [item_id])).get(item_id)
    if item is None or item.deleted_at is not None:
        raise wrong("item_id")
    if item.source != "made":
        raise wrong("item_id", "not_applicable")
    return item


async def find(
    db: AsyncSession, kind: type[Recipe], recipe_id: uuid.UUID, *, lock: bool = False
) -> tuple[Any, Item]:
    row = await repository.recipe_by_id(db, kind, recipe_id, lock=lock)
    if row is None:
        raise not_found()
    return row[0], row[1]


async def changeable(
    db: AsyncSession, kind: type[Recipe], recipe_id: uuid.UUID, version: int
) -> tuple[Any, Item]:
    recipe, item = await find(db, kind, recipe_id, lock=True)
    if recipe.deleted_at is not None:
        raise AppError(409, "record_deleted", "error.record_deleted")
    await check_version(db, kind_of(recipe), recipe, version)
    return recipe, item


async def keep_version(db: AsyncSession, recipe: Recipe, content: dict[str, Any]) -> None:
    """The content as it is now, under the number of the present revision (FR-MFD-16)."""
    actor = actor_var.get()
    own = {"bom_id": recipe.id} if isinstance(recipe, Bom) else {"routing_id": recipe.id}
    db.add(
        RecipeVersion(
            **own,
            number=recipe.revision,
            content=content,
            actor_kind=actor.kind,
            actor_name=actor.name,
        )
    )
    await db.flush()


async def record_created(db: AsyncSession, recipe: Recipe, item: Item) -> None:
    content: Changes = {
        name: (None, value) for name in HEAD if (value := getattr(recipe, name)) is not None
    }
    name = label(recipe, item)
    product_name = {"product": (None, f"{item.code} {item.name}")}
    await record(db, "create", kind_of(recipe), recipe.id, name, {**content, **product_name})


def head_of(recipe: Recipe) -> dict[str, Any]:
    """The part of the log that a change can touch; the versions show the content."""
    return {name: getattr(recipe, name) for name in (*HEAD, "revision")}


async def record_changed(
    db: AsyncSession, recipe: Recipe, item: Item, before: dict[str, Any]
) -> None:
    if differences := changed(before, head_of(recipe)):
        await record(db, "update", kind_of(recipe), recipe.id, label(recipe, item), differences)


async def delete(db: AsyncSession, recipe: Recipe, item: Item) -> None:
    recipe.deleted_at = func.now()  # type: ignore[assignment]
    await record(db, "delete", kind_of(recipe), recipe.id, label(recipe, item))


async def restore(db: AsyncSession, recipe: Recipe, item: Item) -> None:
    recipe.deleted_at = None
    await record(db, "restore", kind_of(recipe), recipe.id, label(recipe, item))


def uses_deleted(names: list[str]) -> AppError:
    details = {"names": ", ".join(names)}
    return AppError(409, "uses_deleted", "error.uses_deleted", details=details)


async def versions(
    database: Database, kind: type[Recipe], recipe_id: uuid.UUID
) -> Sequence[Row[int, datetime, str, str | None]]:
    """(number, at, kind of actor, name) of each, the newest first"""
    async with database.begin() as db:
        recipe, _ = await find(db, kind, recipe_id)
        return await repository.list_versions(db, recipe)


async def one_version(
    database: Database, kind: type[Recipe], recipe_id: uuid.UUID, number: int
) -> RecipeVersion:
    async with database.begin() as db:
        recipe, _ = await find(db, kind, recipe_id)
        found = await repository.version_by_number(db, recipe, number)
    if found is None:
        raise not_found()
    return found


def refusal(error: IntegrityError) -> Exception:
    match broken_constraint(error):
        case (
            "uq_bom_tenant_id_code" | "uq_routing_tenant_id_code" | "uq_work_center_tenant_id_code"
        ):
            return AppError(409, "number_taken", "error.number_taken", ["code"])
        case str(name) if name.startswith(("fk_bom", "fk_operation")):
            # somebody has changed a unit or a work center in this moment
            return AppError(409, "conflict", "error.conflict")
        case _:
            return error
