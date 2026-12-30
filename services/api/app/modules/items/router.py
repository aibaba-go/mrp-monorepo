"""Endpoints for items, groups and units (FR-ITM)."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.access import Access, database, requires
from app.core.lists import Listing, Page
from app.core.once import Submission, submission
from app.core.versions import based_on
from app.modules.items import schemas, service

router = APIRouter(prefix="/api/v1")
Db = Annotated[Any, Depends(database)]
BasedOn = Annotated[int, Depends(based_on)]
Sent = Annotated[Submission, Depends(submission)]
Reader = Annotated[Access, Depends(requires("items", "read"))]
Creator = Annotated[Access, Depends(requires("items", "create"))]
Editor = Annotated[Access, Depends(requires("items", "update"))]
Remover = Annotated[Access, Depends(requires("items", "delete"))]

items = APIRouter(prefix="/items", tags=["items"])


def _shown[T: schemas.ItemSummary](kind: type[T], view: service.ItemView, reader: Access) -> T:
    """A price that the reader may not see is not in the answer at all (FR-ITM-15); therefore the
    endpoints have `response_model_exclude_unset`."""
    item = view.item
    known = {name: getattr(item, name) for name in kind.model_fields if hasattr(item, name)}
    if not service.may_see_prices(reader):
        del known["selling_price"]
    return kind(
        **known,
        group_name=view.group.name,
        unit_name=view.unit_name,
        deleted=item.deleted_at is not None,
    )


@items.get("", operation_id="listItems", response_model_exclude_unset=True)
async def list_items(
    reader: Reader,
    db: Db,
    listing: Listing,
    group_id: uuid.UUID | None = None,
    source: schemas.Source | None = None,
    is_sellable: bool | None = None,
    state: schemas.State | None = None,
    deleted: bool = False,
    is_stocked: bool | None = None,
) -> Page[schemas.ItemSummary]:
    wanted = service.ItemFilter(group_id, source, is_sellable, state, deleted, is_stocked)
    rows, total, more = await service.list_items(db, reader, listing, wanted)
    return Page(
        items=[_shown(schemas.ItemSummary, view, reader) for view in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@items.post("", operation_id="createItem", status_code=201, response_model_exclude_unset=True)
async def create_item(
    body: schemas.NewItem, actor: Creator, sent: Sent, db: Db
) -> schemas.ItemDetails:
    values = body.model_dump()
    if "selling_price" not in body.model_fields_set:
        del values["selling_price"]
    view = await service.create_item(db, actor, sent, values)
    return _shown(schemas.ItemDetails, view, actor)


@items.get("/{item_id}", operation_id="getItem", response_model_exclude_unset=True)
async def get_item(item_id: uuid.UUID, reader: Reader, db: Db) -> schemas.ItemDetails:
    return _shown(schemas.ItemDetails, await service.get_item(db, item_id), reader)


@items.patch("/{item_id}", operation_id="updateItem", response_model_exclude_unset=True)
async def update_item(
    item_id: uuid.UUID, body: schemas.ItemChange, actor: Editor, version: BasedOn, db: Db
) -> schemas.ItemDetails:
    values = body.model_dump(exclude_unset=True)
    view = await service.update_item(db, actor, item_id, version, values)
    return _shown(schemas.ItemDetails, view, actor)


@items.delete("/{item_id}", operation_id="deleteItem", status_code=204)
async def delete_item(item_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db) -> None:
    await service.delete_item(db, item_id, version)


@items.post("/{item_id}/restore", operation_id="restoreItem", response_model_exclude_unset=True)
async def restore_item(
    item_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db
) -> schemas.ItemDetails:
    return _shown(schemas.ItemDetails, await service.restore_item(db, item_id, version), actor)


groups = APIRouter(prefix="/item-groups", tags=["items"])


@groups.get("", operation_id="listItemGroups")
async def list_groups(reader: Reader, db: Db) -> list[schemas.Group]:
    return [schemas.Group.model_validate(group) for group in await service.list_groups(db)]


@groups.post("", operation_id="createItemGroup", status_code=201)
async def create_group(body: schemas.NewGroup, actor: Creator, sent: Sent, db: Db) -> schemas.Group:
    return schemas.Group.model_validate(await service.create_group(db, sent, body.name, body.code))


@groups.patch("/{group_id}", operation_id="updateItemGroup")
async def update_group(
    group_id: uuid.UUID, body: schemas.GroupChange, actor: Editor, version: BasedOn, db: Db
) -> schemas.Group:
    values = body.model_dump(exclude_unset=True)
    return schemas.Group.model_validate(await service.update_group(db, group_id, version, values))


@groups.delete("/{group_id}", operation_id="deleteItemGroup", status_code=204)
async def delete_group(group_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db) -> None:
    await service.delete_group(db, group_id, version)


units = APIRouter(prefix="/units", tags=["items"])


def _unit(view: service.UnitView) -> schemas.UnitDetails:
    return schemas.UnitDetails(
        id=view.unit.id,
        name=view.unit.name,
        conversions=[schemas.Conversion.model_validate(c) for c in view.conversions],
        version=view.unit.version,
    )


@units.get("", operation_id="listUnits")
async def list_units(reader: Reader, db: Db) -> list[schemas.UnitDetails]:
    return [_unit(view) for view in await service.list_units(db)]


@units.post("", operation_id="createUnit", status_code=201)
async def create_unit(
    body: schemas.NewUnit, actor: Creator, sent: Sent, db: Db
) -> schemas.UnitDetails:
    conversions = [(c.name, c.quantity) for c in body.conversions]
    return _unit(await service.create_unit(db, sent, body.name, conversions))


@units.patch("/{unit_id}", operation_id="updateUnit")
async def update_unit(
    unit_id: uuid.UUID, body: schemas.UnitChange, actor: Editor, version: BasedOn, db: Db
) -> schemas.UnitDetails:
    conversions = None
    if "conversions" in body.model_fields_set:
        conversions = [(c.name, c.quantity) for c in body.conversions]
    return _unit(await service.update_unit(db, unit_id, version, body.name, conversions))


@units.delete("/{unit_id}", operation_id="deleteUnit", status_code=204)
async def delete_unit(unit_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db) -> None:
    await service.delete_unit(db, unit_id, version)


for part in (items, groups, units):
    router.include_router(part)
