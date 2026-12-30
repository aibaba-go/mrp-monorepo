"""Endpoints for feedback of customers, and for the end of their orders (FR-FBK). As elsewhere,
everybody sees the numbers of linked documents. Where goods came from, costs and margins are only
for those whose other rights allow it."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, BaseModel, Field

from app.core.access import Access, database, requires
from app.core.errors import AppError
from app.core.fields import DECIMAL_TEXT, LEFT_OUT, SIGNED_TEXT, Code, Positive, Text5000
from app.core.lists import Listing, Page
from app.core.once import Submission, submission
from app.core.versions import based_on
from app.modules.feedback import feedback as service
from app.modules.feedback import review

router = APIRouter(prefix="/api/v1/feedback", tags=["feedback"])
orders_router = APIRouter(prefix="/api/v1/customer-orders", tags=["feedback"])
Db = Annotated[Any, Depends(database)]
BasedOn = Annotated[int, Depends(based_on)]
Sent = Annotated[Submission, Depends(submission)]
Reader = Annotated[Access, Depends(requires("feedback", "read"))]
Creator = Annotated[Access, Depends(requires("feedback", "create"))]
Editor = Annotated[Access, Depends(requires("feedback", "update"))]
Remover = Annotated[Access, Depends(requires("feedback", "delete"))]
OrderReader = Annotated[Access, Depends(requires("customer_orders", "read"))]
OrderEditor = Annotated[Access, Depends(requires("customer_orders", "update"))]


async def _may_replace(actor: Editor) -> Access:
    if not {"customer_orders:create", "prices:read"} <= set(actor.permissions):
        raise AppError(403, "forbidden", "error.forbidden")
    return actor


Replacer = Annotated[Access, Depends(_may_replace)]
Amount = Annotated[Decimal, *DECIMAL_TEXT]
Difference = Annotated[Decimal, *SIGNED_TEXT]
Kind = Literal["quality", "quantity", "delivery", "packaging", "other"]
Status = Literal["open", "in_progress", "done"]
Solution = Literal["nothing", "replacement", "rework", "bom_change"]


# ---- what is sent


class NewFeedback(BaseModel):
    order_id: uuid.UUID
    kind: Kind
    text: Text5000
    reported_on: date | None = Field(default=None, description="Left out: today")
    manager_id: uuid.UUID | None = None
    shipment_id: uuid.UUID | None = None
    shipment_line_id: uuid.UUID | None = Field(default=None, description="Which goods")
    quantity: Positive | None = Field(default=None, description="So many of them")


class FeedbackChange(BaseModel):
    """Only the fields that change."""

    code: Code = LEFT_OUT
    kind: Kind = LEFT_OUT
    text: Text5000 = LEFT_OUT
    reported_on: date = LEFT_OUT
    manager_id: uuid.UUID | None = None
    shipment_id: uuid.UUID | None = None
    shipment_line_id: uuid.UUID | None = None
    quantity: Positive | None = None
    replacement_id: uuid.UUID | None = Field(
        default=None, description="Another order of the same customer"
    )
    manufacturing_order_id: uuid.UUID | None = None
    bom_id: uuid.UUID | None = None


class FeedbackEnd(BaseModel):
    solution: Solution
    result: Text5000


# ---- what comes back


class FeedbackInList(BaseModel):
    id: uuid.UUID
    code: str
    order_id: uuid.UUID
    order_code: str
    customer_name: str
    kind: Kind
    text: str
    status: Status
    solution: Solution | None
    reported_on: date
    manager_id: uuid.UUID | None
    manager_name: str | None


class FeedbackDetails(FeedbackInList):
    customer_id: uuid.UUID
    customer_code: str
    shipment_id: uuid.UUID | None
    shipment_code: str | None
    shipment_line_id: uuid.UUID | None
    description: str | None = Field(description="Of the goods")
    item_id: uuid.UUID | None
    lot_id: uuid.UUID | None
    lot_code: str | None
    unit_name: str | None
    quantity: Amount | None
    result: str | None
    done_at: AwareDatetime | None
    replacement_id: uuid.UUID | None
    replacement_code: str | None
    manufacturing_order_id: uuid.UUID | None
    manufacturing_order_code: str | None
    bom_id: uuid.UUID | None
    bom_code: str | None
    version: int


class MadeWith(BaseModel):
    order_id: uuid.UUID
    code: str
    bom_id: uuid.UUID | None
    bom_code: str | None
    bom_revision: int | None


class BoughtWith(BaseModel):
    order_id: uuid.UUID
    code: str
    vendor_id: uuid.UUID | None
    vendor_name: str | None


class OtherOrder(BaseModel):
    order_id: uuid.UUID
    code: str
    customer_name: str


class GoodsSource(BaseModel):
    """Empty: it is not known, or this person may not see it."""

    made: MadeWith | None
    bought: BoughtWith | None
    others: list[OtherOrder] = Field(description="They have got some of the same lot")


class OrderCosts(BaseModel):
    """In the currency of the company."""

    quoted: Amount
    actual: Amount
    more: Difference = Field(description="Below 0: it has cost less")
    is_complete: bool = Field(description="False: some lines are not in these figures")
    quoted_margin: Difference | None = Field(description="Percent; only for who may see prices")
    actual_margin: Difference | None


class OrderComparison(BaseModel):
    due_on: date | None = Field(description="Of the line that was the latest")
    ready_on: date | None = Field(description="When all of that line had left")
    shipped_on: date = Field(description="The last shipment")
    delivered_on: date | None
    days_late: int | None = Field(description="Below 0: early")
    has_quotation: bool
    costs: OrderCosts | None = Field(description="Only for who may see costs")


class OrderEnd(BaseModel):
    closed_at: AwareDatetime | None
    version: int


def _head(row: service.ListedFeedback | service.FeedbackView) -> dict[str, Any]:
    one = row.feedback
    names = ("id", "code", "order_id", "kind", "text", "status", "solution", "reported_on")
    return {name: getattr(one, name) for name in (*names, "manager_id")} | {
        "order_code": row.order.code,
        "customer_name": row.customer.name,
        "manager_name": row.manager_name,
    }


def _shown(view: service.FeedbackView) -> FeedbackDetails:
    one, goods = view.feedback, view.goods
    return FeedbackDetails(
        **_head(view),
        customer_id=view.customer.id,
        customer_code=view.customer.code,
        shipment_id=one.shipment_id,
        shipment_code=view.shipment_code,
        shipment_line_id=one.shipment_line_id,
        description=goods.line.description if goods else None,
        item_id=goods.line.item_id if goods else None,
        lot_id=goods.line.lot_id if goods else None,
        lot_code=view.lot.code if view.lot else None,
        unit_name=goods.unit_name if goods else None,
        quantity=one.quantity,
        result=one.result,
        done_at=one.done_at,
        replacement_id=one.replacement_id,
        replacement_code=view.replacement_code,
        manufacturing_order_id=one.manufacturing_order_id,
        manufacturing_order_code=view.manufacturing_order_code,
        bom_id=one.bom_id,
        bom_code=view.bom_code,
        version=one.version,
    )


@router.get("", operation_id="listFeedback")
async def list_feedback(
    reader: Reader,
    db: Db,
    listing: Listing,
    status: Status | None = None,
    kind: Kind | None = None,
    manager_id: uuid.UUID | None = None,
    order_id: uuid.UUID | None = None,
    replacement_id: Annotated[
        uuid.UUID | None, Query(description="The order that replaces the goods")
    ] = None,
) -> Page[FeedbackInList]:
    wanted = service.FeedbackFilter(status, kind, manager_id, order_id, replacement_id)
    rows, total, more = await service.list_page(db, listing, wanted)
    return Page(
        items=[FeedbackInList(**_head(row)) for row in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.post("", operation_id="createFeedback", status_code=201)
async def create(body: NewFeedback, actor: Creator, sent: Sent, db: Db) -> FeedbackDetails:
    """A closed order is open again then."""
    values = {name: value for name, value in body if name != "order_id"}
    return _shown(await service.create(db, sent, body.order_id, values))


@router.get("/{feedback_id}", operation_id="getFeedback")
async def get_feedback(feedback_id: uuid.UUID, reader: Reader, db: Db) -> FeedbackDetails:
    return _shown(await service.get(db, feedback_id))


@router.get("/{feedback_id}/source", operation_id="getFeedbackSource")
async def get_source(feedback_id: uuid.UUID, reader: Reader, db: Db) -> GoodsSource:
    """Where its goods came from, and who else has got some of them."""
    found, may = await review.source(db, feedback_id), reader.permissions
    made, bought = found.made, found.bought
    boms, vendors = "boms:read" in may, "vendors:read" in may
    return GoodsSource(
        made=MadeWith(
            order_id=made.order_id,
            code=made.code,
            bom_id=made.bom_id if boms else None,
            bom_code=made.bom_code if boms else None,
            bom_revision=made.bom_revision if boms else None,
        )
        if made and "manufacturing_orders:read" in may
        else None,
        bought=BoughtWith(
            order_id=bought.order_id,
            code=bought.code,
            vendor_id=bought.vendor_id if vendors else None,
            vendor_name=bought.vendor_name if vendors else None,
        )
        if bought and "purchase_orders:read" in may
        else None,
        others=[
            OtherOrder(order_id=order.id, code=order.code, customer_name=customer.name)
            for order, customer in found.others
        ]
        if "customer_orders:read" in may
        else [],
    )


@router.patch("/{feedback_id}", operation_id="updateFeedback")
async def update(
    feedback_id: uuid.UUID, body: FeedbackChange, actor: Editor, version: BasedOn, db: Db
) -> FeedbackDetails:
    """Not after it is done."""
    values = {name: value for name, value in body if name in body.model_fields_set}
    return _shown(await service.update(db, feedback_id, version, values))


@router.post("/{feedback_id}/start", operation_id="startFeedback")
async def start(feedback_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db) -> FeedbackDetails:
    return _shown(await service.start(db, feedback_id, version))


@router.post("/{feedback_id}/finish", operation_id="finishFeedback")
async def finish(
    feedback_id: uuid.UUID, body: FeedbackEnd, actor: Editor, version: BasedOn, db: Db
) -> FeedbackDetails:
    return _shown(await service.finish(db, feedback_id, version, body.solution, body.result))


@router.post("/{feedback_id}/reopen", operation_id="reopenFeedback")
async def reopen(
    feedback_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db
) -> FeedbackDetails:
    return _shown(await service.reopen(db, feedback_id, version))


@router.post("/{feedback_id}/replacement", operation_id="replaceGoods", status_code=201)
async def replace(feedback_id: uuid.UUID, actor: Replacer, sent: Sent, db: Db) -> FeedbackDetails:
    """A draft of an order with the same goods, which cost nothing."""
    return _shown(await service.replace(db, sent, feedback_id))


@router.delete("/{feedback_id}", operation_id="deleteFeedback", status_code=204)
async def delete(feedback_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db) -> None:
    await service.delete(db, feedback_id, version)


# ---- the end of an order


@orders_router.post("/{order_id}/close", operation_id="closeCustomerOrder")
async def close(order_id: uuid.UUID, actor: OrderEditor, version: BasedOn, db: Db) -> OrderEnd:
    """When everything was received, and no feedback is left to be dealt with."""
    order = await service.close(db, order_id, version)
    return OrderEnd(closed_at=order.closed_at, version=order.version)


@orders_router.post("/{order_id}/open-again", operation_id="openCustomerOrderAgain")
async def open_again(order_id: uuid.UUID, actor: OrderEditor, version: BasedOn, db: Db) -> OrderEnd:
    order = await service.open_again(db, order_id, version)
    return OrderEnd(closed_at=order.closed_at, version=order.version)


@orders_router.get("/{order_id}/comparison", operation_id="compareCustomerOrder")
async def compare(order_id: uuid.UUID, reader: OrderReader, db: Db) -> OrderComparison:
    """How it went, compared with what was promised and quoted; once everything has left."""
    found, may = await review.comparison(db, order_id), reader.permissions
    costs = found.costs if "costs:read" in may else None
    margins = "prices:read" in may
    return OrderComparison(
        due_on=found.due_on,
        ready_on=found.ready_on,
        shipped_on=found.shipped_on,
        delivered_on=found.delivered_on,
        days_late=found.days_late,
        has_quotation=found.costs is not None,
        costs=OrderCosts(
            quoted=costs.quoted,
            actual=costs.actual,
            more=costs.more,
            is_complete=costs.complete,
            quoted_margin=costs.quoted_margin if margins else None,
            actual_margin=costs.actual_margin if margins else None,
        )
        if costs
        else None,
    )
