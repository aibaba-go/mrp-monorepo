"""Endpoints for work centers, routings and BOMs (FR-MFD)."""

import uuid
from collections.abc import Sequence
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel

from app.core.access import Access, database, requires
from app.core.lists import Listing, Page
from app.core.once import Submission, submission
from app.core.versions import based_on
from app.modules.items.service import Item
from app.modules.recipes import boms, common, routings, schemas, work_centers
from app.modules.recipes.models import Bom, RecipeVersion, Routing, WorkCenter

router = APIRouter(prefix="/api/v1", tags=["recipes"])
Db = Annotated[Any, Depends(database)]
BasedOn = Annotated[int, Depends(based_on)]
Sent = Annotated[Submission, Depends(submission)]
Number = Annotated[int, Path(ge=1, le=2_000_000_000)]  # of a version


def _sent(body: BaseModel) -> dict[str, Any]:
    """Only what was sent; `model_dump` would make text of the numbers."""
    return {name: value for name, value in body if name in body.model_fields_set}


# ---- work centers; answers without costs for people who may not see them, therefore
# ---- `response_model_exclude_unset`


def _center(center: WorkCenter, reader: Access) -> schemas.WorkCenter:
    names = ["id", "code", "name", "kind", "version"]
    if common.may_see_costs(reader):
        names.append("hourly_rate")
    return schemas.WorkCenter(**{name: getattr(center, name) for name in names})


@router.get("/work-centers", operation_id="listWorkCenters", response_model_exclude_unset=True)
async def list_work_centers(
    reader: Annotated[Access, Depends(requires("work_centers", "read"))], db: Db
) -> list[schemas.WorkCenter]:
    return [_center(center, reader) for center in await work_centers.list_all(db)]


@router.post(
    "/work-centers",
    operation_id="createWorkCenter",
    status_code=201,
    response_model_exclude_unset=True,
)
async def create_work_center(
    body: schemas.NewWorkCenter,
    actor: Annotated[Access, Depends(requires("work_centers", "create"))],
    sent: Sent,
    db: Db,
) -> schemas.WorkCenter:
    values = {"kind": body.kind, **_sent(body)}
    return _center(await work_centers.create(db, actor, sent, values), actor)


@router.patch(
    "/work-centers/{center_id}",
    operation_id="updateWorkCenter",
    response_model_exclude_unset=True,
)
async def update_work_center(
    center_id: uuid.UUID,
    body: schemas.WorkCenterChange,
    actor: Annotated[Access, Depends(requires("work_centers", "update"))],
    version: BasedOn,
    db: Db,
) -> schemas.WorkCenter:
    return _center(await work_centers.update(db, actor, center_id, version, _sent(body)), actor)


@router.delete("/work-centers/{center_id}", operation_id="deleteWorkCenter", status_code=204)
async def delete_work_center(
    center_id: uuid.UUID,
    actor: Annotated[Access, Depends(requires("work_centers", "delete"))],
    version: BasedOn,
    db: Db,
) -> None:
    await work_centers.delete(db, center_id, version)


# ---- what BOMs and routings have in common


def _summary(recipe: Bom | Routing, item: Item) -> dict[str, Any]:
    return {
        "id": recipe.id,
        "code": recipe.code,
        "name": recipe.name,
        "item_id": item.id,
        "item_code": item.code,
        "item_name": item.name,
        "revision": recipe.revision,
        "deleted": recipe.deleted_at is not None,
    }


def _page(found: tuple[Any, int, bool], listing: Listing) -> Page[schemas.RecipeInList]:
    rows, total, more = found
    return Page(
        items=[schemas.RecipeInList(**_summary(row[0], row[1]), parts=row[2]) for row in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


def _versions(found: Sequence[Any]) -> list[schemas.VersionSummary]:
    return [schemas.VersionSummary.model_validate(version) for version in found]


def _past(version: RecipeVersion) -> dict[str, Any]:
    return schemas.VersionSummary.model_validate(version).model_dump()


# ---- routings

RoutingReader = Annotated[Access, Depends(requires("routings", "read"))]
RoutingRemover = Annotated[Access, Depends(requires("routings", "delete"))]


def _routing(view: routings.RoutingView, reader: Access) -> schemas.RoutingDetails:
    hidden = () if common.may_see_costs(reader) else routings.COSTS
    operations: list[schemas.Operation] = []
    for operation, center in view.operations:
        names = [n for n in schemas.Operation.model_fields if n not in hidden]
        known = {n: getattr(operation, n) for n in names if n != "work_center_name"}
        operations.append(schemas.Operation(**known, work_center_name=center.name))
    return schemas.RoutingDetails(
        **_summary(view.routing, view.item),
        notes=view.routing.notes,
        operations=operations,
        version=view.routing.version,
    )


def _with_operations(body: schemas.NewRouting | schemas.RoutingChange) -> dict[str, Any]:
    """Costs that were not sent are not there (AC-MFD-28); other fields have their defaults."""
    values = dict(body) if isinstance(body, schemas.NewRouting) else _sent(body)
    if "operations" in values:
        values["operations"] = [
            {n: v for n, v in o if n not in routings.COSTS or n in o.model_fields_set}
            for o in body.operations
        ]
    return values


@router.get("/routings", operation_id="listRoutings")
async def list_routings(
    reader: RoutingReader,
    db: Db,
    listing: Listing,
    item_id: uuid.UUID | None = None,
    deleted: bool = False,
) -> Page[schemas.RecipeInList]:
    found = await routings.list_page(db, listing, item_id=item_id, deleted=deleted)
    return _page(found, listing)


@router.post(
    "/routings",
    operation_id="createRouting",
    status_code=201,
    response_model_exclude_unset=True,
)
async def create_routing(
    body: schemas.NewRouting,
    actor: Annotated[Access, Depends(requires("routings", "create"))],
    sent: Sent,
    db: Db,
) -> schemas.RoutingDetails:
    return _routing(await routings.create(db, actor, sent, _with_operations(body)), actor)


@router.get("/routings/{routing_id}", operation_id="getRouting", response_model_exclude_unset=True)
async def get_routing(
    routing_id: uuid.UUID, reader: RoutingReader, db: Db
) -> schemas.RoutingDetails:
    return _routing(await routings.get(db, routing_id), reader)


@router.patch(
    "/routings/{routing_id}", operation_id="updateRouting", response_model_exclude_unset=True
)
async def update_routing(
    routing_id: uuid.UUID,
    body: schemas.RoutingChange,
    actor: Annotated[Access, Depends(requires("routings", "update"))],
    version: BasedOn,
    db: Db,
) -> schemas.RoutingDetails:
    values = _with_operations(body)
    return _routing(await routings.update(db, actor, routing_id, version, values), actor)


@router.delete("/routings/{routing_id}", operation_id="deleteRouting", status_code=204)
async def delete_routing(
    routing_id: uuid.UUID, actor: RoutingRemover, version: BasedOn, db: Db
) -> None:
    await routings.delete(db, routing_id, version)


@router.post(
    "/routings/{routing_id}/restore",
    operation_id="restoreRouting",
    response_model_exclude_unset=True,
)
async def restore_routing(
    routing_id: uuid.UUID, actor: RoutingRemover, version: BasedOn, db: Db
) -> schemas.RoutingDetails:
    return _routing(await routings.restore(db, routing_id, version), actor)


@router.get("/routings/{routing_id}/versions", operation_id="listRoutingVersions")
async def list_routing_versions(
    routing_id: uuid.UUID, reader: RoutingReader, db: Db
) -> list[schemas.VersionSummary]:
    return _versions(await common.versions(db, Routing, routing_id))


@router.get(
    "/routings/{routing_id}/versions/{number}",
    operation_id="getRoutingVersion",
    response_model_exclude_unset=True,
)
async def get_routing_version(
    routing_id: uuid.UUID, number: Number, reader: RoutingReader, db: Db
) -> schemas.RoutingVersion:
    version = await common.one_version(db, Routing, routing_id, number)
    hidden = () if common.may_see_costs(reader) else routings.COSTS
    operations = [
        schemas.PastOperation(**{n: v for n, v in operation.items() if n not in hidden})
        for operation in version.content["operations"]
    ]
    return schemas.RoutingVersion(**_past(version), operations=operations)


# ---- BOMs

BomReader = Annotated[Access, Depends(requires("boms", "read"))]
BomEditor = Annotated[Access, Depends(requires("boms", "update"))]
BomRemover = Annotated[Access, Depends(requires("boms", "delete"))]


def _bom(view: boms.BomView) -> schemas.BomDetails:
    return schemas.BomDetails(
        **_summary(view.bom, view.item),
        notes=view.bom.notes,
        lines=[
            schemas.Line(
                item_id=line.item.id,
                item_code=line.item.code,
                item_name=line.item.name,
                source=line.item.source,  # type: ignore[arg-type]
                unit_name=line.unit_name,
                quantity=line.line.quantity,
                sub_unit=line.line.sub_unit,
                notes=line.line.notes,
            )
            for line in view.lines
        ],
        routings=[
            schemas.RoutingOfBom(id=r.id, code=r.code, name=r.name or view.item.name)
            for r in view.routings
        ],
        version=view.bom.version,
    )


def _with_lines(values: dict[str, Any]) -> dict[str, Any]:
    if "lines" in values:
        values["lines"] = [dict(line) for line in values["lines"]]
    return values


@router.get("/boms", operation_id="listBoms")
async def list_boms(
    reader: BomReader,
    db: Db,
    listing: Listing,
    item_id: uuid.UUID | None = None,
    part_id: uuid.UUID | None = None,
    deleted: bool = False,
) -> Page[schemas.RecipeInList]:
    found = await boms.list_page(db, listing, item_id=item_id, part_id=part_id, deleted=deleted)
    return _page(found, listing)


@router.post("/boms", operation_id="createBom", status_code=201)
async def create_bom(
    body: schemas.NewBom,
    actor: Annotated[Access, Depends(requires("boms", "create"))],
    sent: Sent,
    db: Db,
) -> schemas.BomDetails:
    return _bom(await boms.create(db, sent, _with_lines(dict(body))))


@router.post("/boms/replace-part", operation_id="replacePart")
async def replace_part(body: schemas.PartReplacement, actor: BomEditor, db: Db) -> schemas.Replaced:
    count = await boms.replace_part(
        db, body.old_item_id, body.new_item_id, body.factor, body.bom_ids
    )
    return schemas.Replaced(boms=count)


@router.get("/boms/{bom_id}", operation_id="getBom")
async def get_bom(bom_id: uuid.UUID, reader: BomReader, db: Db) -> schemas.BomDetails:
    return _bom(await boms.get(db, bom_id))


@router.patch("/boms/{bom_id}", operation_id="updateBom")
async def update_bom(
    bom_id: uuid.UUID, body: schemas.BomChange, actor: BomEditor, version: BasedOn, db: Db
) -> schemas.BomDetails:
    return _bom(await boms.update(db, bom_id, version, _with_lines(_sent(body))))


@router.delete("/boms/{bom_id}", operation_id="deleteBom", status_code=204)
async def delete_bom(bom_id: uuid.UUID, actor: BomRemover, version: BasedOn, db: Db) -> None:
    await boms.delete(db, bom_id, version)


@router.post("/boms/{bom_id}/restore", operation_id="restoreBom")
async def restore_bom(
    bom_id: uuid.UUID, actor: BomRemover, version: BasedOn, db: Db
) -> schemas.BomDetails:
    return _bom(await boms.restore(db, bom_id, version))


@router.get("/boms/{bom_id}/tree", operation_id="getBomTree")
async def get_bom_tree(
    bom_id: uuid.UUID, reader: BomReader, db: Db, quantity: schemas.Positive
) -> schemas.Tree:
    rows, more = await boms.tree(db, bom_id, quantity)
    return schemas.Tree(
        rows=[
            schemas.TreeRow(
                number=row.number,
                level=row.level,
                item_id=row.item.id,
                item_code=row.item.code,
                item_name=row.item.name,
                source=row.item.source,  # type: ignore[arg-type]
                unit_name=row.unit_name,
                quantity=row.quantity,
                bom_id=row.bom and row.bom.id,
                bom_code=row.bom and row.bom.code,
            )
            for row in rows
        ],
        more=more,
    )


@router.get("/boms/{bom_id}/versions", operation_id="listBomVersions")
async def list_bom_versions(
    bom_id: uuid.UUID, reader: BomReader, db: Db
) -> list[schemas.VersionSummary]:
    return _versions(await common.versions(db, Bom, bom_id))


@router.get("/boms/{bom_id}/versions/{number}", operation_id="getBomVersion")
async def get_bom_version(
    bom_id: uuid.UUID, number: Number, reader: BomReader, db: Db
) -> schemas.BomVersion:
    version = await common.one_version(db, Bom, bom_id, number)
    return schemas.BomVersion(**_past(version), **version.content)
