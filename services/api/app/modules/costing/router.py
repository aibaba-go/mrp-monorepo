"""Endpoints for cost estimates (FR-CST)."""

import uuid
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.core.access import Access, database, requires
from app.core.fields import DECIMAL_TEXT, Positive
from app.modules.costing import service

router = APIRouter(prefix="/api/v1", tags=["costing"])
Amount = Annotated[Decimal, *DECIMAL_TEXT]


class PartCost(BaseModel):
    """What is bought, over all levels."""

    model_config = ConfigDict(from_attributes=True)

    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit_name: str
    quantity: Amount
    vendor_id: uuid.UUID | None
    vendor_name: str | None
    price: Amount | None = Field(description="Of the purchase terms, in their currency and unit")
    price_unit: str | None
    currency: str | None
    lead_time_days: int | None
    cost: Amount | None = Field(description="Empty when it is not known, see `problem`")
    problem: service.Problem | None


class OperationCost(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    item_code: str
    item_name: str
    routing_id: uuid.UUID
    routing_code: str
    work_center_name: str
    description: str
    quantity: Amount
    minutes: Amount
    cost: Amount


class Estimate(BaseModel):
    """In the currency of the company."""

    model_config = ConfigDict(from_attributes=True)

    quantity: Amount
    materials: Amount
    operations: Amount
    total: Amount
    per_piece: Amount
    complete: bool = Field(description="False: some costs are not known, and not in the sums")
    lead_time_days: int | None = Field(description="The longest of all that is bought")
    lead_time_complete: bool
    without_routing: list[str] = Field(description="Products and parts that are made without one")
    part_costs: list[PartCost]
    operation_costs: list[OperationCost]


@router.get(
    "/boms/{bom_id}/cost",
    operation_id="estimateCost",
    dependencies=[Depends(requires("costs", "read"))],
)
async def estimate_cost(
    bom_id: uuid.UUID,
    reader: Annotated[Access, Depends(requires("boms", "read"))],
    db: Annotated[Any, Depends(database)],
    quantity: Annotated[list[Positive], Query(min_length=1, max_length=5)],
) -> list[Estimate]:
    return [Estimate.model_validate(one) for one in await service.estimate(db, bom_id, quantity)]
