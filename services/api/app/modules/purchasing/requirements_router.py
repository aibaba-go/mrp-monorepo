"""Endpoints for what has to be bought (FR-PUR-08, 09, 19, FR-INV-13). Prices are left out for those
who may not see costs, as the answer has `response_model_exclude_unset`."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.core.access import Access
from app.core.clock import local_today
from app.core.fields import SIGNED_TEXT, Currency, Factor, Positive, Quantity
from app.modules.purchasing import requirements as service
from app.modules.purchasing.order_router import Amount, Creator, Db, Reader, Sent
from app.modules.purchasing.service import may_see_costs

Signed = Annotated[Decimal, *SIGNED_TEXT]
router = APIRouter(prefix="/api/v1/requirements", tags=["requirements"])


class RequirementOffer(BaseModel):
    """What a vendor asks for the item."""

    vendor_id: uuid.UUID
    vendor_name: str
    vendor_unit: str | None
    conversion: Factor
    lead_time_days: int | None
    price: Quantity | None = Field(default=None, description="Only for those who may see costs")
    currency: Currency | None = None


class _Row(BaseModel):
    id: uuid.UUID
    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit_name: str
    is_made: bool = Field(description="It is not bought, so it cannot be ordered here")
    missing: Amount = Field(description="What orders wait for")
    in_orders: Amount = Field(description="Of it in purchase orders that were not sent yet")
    seen: Amount = Field(description="Of the item in all of those; send it back when ordering")
    suggested: Amount
    offers: list[RequirementOffer] = Field(description="The best vendor first")


class RequirementRow(_Row):
    order_kind: Literal["customer_order", "manufacturing_order"]
    order_id: uuid.UUID
    order_code: str
    needed_on: date
    order_by: date = Field(description="The last day on which it comes in time")
    is_late: bool


class ReorderRow(_Row):
    projected: Signed
    reorder_point: Amount


class RequirementLists(BaseModel):
    requirements: list[RequirementRow] = Field(description="The most urgent first")
    reorders: list[ReorderRow]
    more: bool = Field(description="There are more than these")


class RequirementToOrder(BaseModel):
    id: uuid.UUID
    is_reorder: bool = Field(default=False, description="Of the reorder list")
    quantity: Positive = Field(description="In the unit of the item")
    vendor_id: uuid.UUID
    seen: Amount = Field(description="As the list has shown it; refused when it has changed")
    suggested: Amount = Field(description="The same")


class RequirementsToOrder(BaseModel):
    lines: Annotated[list[RequirementToOrder], Field(min_length=1, max_length=service.MOST_ROWS)]


class MadePurchaseOrder(BaseModel):
    id: uuid.UUID
    code: str


def _known(row: service.Row, reader: Access) -> dict[str, Any]:
    costs = may_see_costs(reader)

    def offer(one: Any) -> RequirementOffer:
        seen: dict[str, Any] = {"price": one.price, "currency": one.currency} if costs else {}
        return RequirementOffer(
            vendor_id=one.vendor_id,
            vendor_name=one.vendor_name,
            vendor_unit=one.vendor_unit,
            conversion=one.conversion,
            lead_time_days=one.lead_time_days,
            **seen,
        )

    return {
        "id": row.id,
        "item_id": row.item.id,
        "item_code": row.item.code,
        "item_name": row.item.name,
        "unit_name": row.unit_name,
        "is_made": row.is_made,
        "in_orders": row.in_orders,
        "seen": row.seen,
        "suggested": row.suggested,
        # the order would tell the prices
        "offers": [
            offer(one)
            for one in (
                row.offers if costs else sorted(row.offers, key=lambda o: o.vendor_name.lower())
            )
        ],
    }


@router.get("", operation_id="listRequirements", response_model_exclude_unset=True)
async def list_requirements(
    reader: Reader, db: Db, q: Annotated[str | None, Query(max_length=200)] = None
) -> RequirementLists:
    found = await service.lists(db, q)
    today = local_today()
    return RequirementLists(
        requirements=[
            RequirementRow(
                **_known(row, reader),
                missing=row.missing,
                order_id=row.order_id,
                order_kind=row.order_kind,  # type: ignore[arg-type]
                order_code=row.order_code,
                needed_on=row.needed_on,
                order_by=row.order_by,
                is_late=row.order_by < today,
            )
            for row in found.requirements
        ],
        reorders=[
            ReorderRow(
                **_known(row, reader),
                missing=row.missing,
                projected=row.projected,
                reorder_point=row.reorder_point,
            )
            for row in found.reorders
        ],
        more=found.more,
    )


@router.post("/order", operation_id="orderRequirements", status_code=201)
async def order(
    body: RequirementsToOrder, actor: Creator, sent: Sent, db: Db
) -> list[MadePurchaseOrder]:
    """One new purchase order for each vendor; none, when one of the rows has changed."""
    wanted = [service.Wanted(**dict(one)) for one in body.lines]
    made = await service.order(db, sent, wanted, actor.membership_id)
    return [MadePurchaseOrder(id=one.id, code=one.code) for one in made]
