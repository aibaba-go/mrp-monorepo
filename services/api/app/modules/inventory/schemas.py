"""Requests and responses of the inventory module. Costs and values are left out for people who may
not see them (FR-INV-20)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field

from app.core.actor import ActorKind
from app.core.fields import (
    DECIMAL_TEXT,
    LEFT_OUT,
    SIGNED_TEXT,
    Code,
    Line500,
    Notes,
    Positive,
    Quantity,
)
from app.core.lists import Page

Amount = Annotated[Decimal, *DECIMAL_TEXT]
Signed = Annotated[Decimal, *SIGNED_TEXT]
UnitCost = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=6), *DECIMAL_TEXT]

LotState = Literal["there", "used_up", "canceled", "expected", "bookable"]
LotStatus = Literal["received", "canceled", "expected"]
LotSource = Literal["manual", "count", "purchase", "production"]
OrderKind = Literal["customer_order", "manufacturing_order"]  # who books goods
WriteOffStatus = Literal["valid", "canceled"]
WriteOffKind = Literal["damaged", "lost", "sample", "internal", "count", "other"]
MoveReason = Literal[
    "manual",
    "count",
    "cancel",
    "write_off",
    "undo",
    "relocation",
    "revaluation",
    "purchase",
    "production",
    "consumption",
    "shipment",
]

_COSTS = "Left out for people who may not see costs"


# ---- locations


class LocationDetails(BaseModel):
    id: uuid.UUID
    code: str
    notes: str | None
    lots: int = Field(description="So many lots with goods are there")
    version: int


class NewLocation(BaseModel):
    code: Code
    notes: Line500 | None = None


class LocationChange(BaseModel):
    code: Code = LEFT_OUT
    notes: Line500 | None = None


# ---- lots


class LotSummary(BaseModel):
    id: uuid.UUID
    code: str
    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit_name: str
    location_id: uuid.UUID
    location_code: str
    status: LotStatus
    source: LotSource
    remaining: Amount
    booked: Amount = Field(description="Of what is left or coming, for orders")
    free: Amount
    received_at: datetime
    expected_quantity: Amount | None = Field(description="What is coming; nothing is there yet")
    expected_on: date | None
    unit_cost: Amount | None = Field(default=None, description=_COSTS)
    value: Amount | None = Field(default=None, description=_COSTS)


class LotDetails(LotSummary):
    quantity: Amount = Field(description="What came in, without what was split off")
    split_from_id: uuid.UUID | None
    split_from_code: str | None
    notes: str | None
    version: int


class NewLot(BaseModel):
    code: Code | None = Field(default=None, description="Empty: the next number")
    item_id: uuid.UUID
    location_id: uuid.UUID
    quantity: Positive
    unit_cost: UnitCost | None = Field(default=None, description="Empty: the usual one")
    received_on: date | None = Field(default=None, description="Empty: now")
    notes: Notes | None = None


class LotChange(BaseModel):
    unit_cost: UnitCost = LEFT_OUT
    notes: Notes | None = None


class LotMove(BaseModel):
    quantity: Positive
    location_id: uuid.UUID


class LotBooking(BaseModel):
    id: uuid.UUID
    order_kind: OrderKind
    order_id: uuid.UUID
    order_code: str
    quantity: Amount
    needed_on: date | None


# ---- write-offs and counting


class WriteOffDetails(BaseModel):
    id: uuid.UUID
    code: str
    lot_id: uuid.UUID
    lot_code: str
    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit_name: str
    quantity: Amount
    kind: WriteOffKind
    note: str | None
    status: WriteOffStatus
    written_off_at: datetime
    value: Amount | None = Field(default=None, description=_COSTS)


class NewWriteOff(BaseModel):
    lot_id: uuid.UUID
    quantity: Positive
    kind: Literal["damaged", "lost", "sample", "internal", "other"]
    note: Line500 | None = Field(default=None, description="Needed for `other`")


class NewCount(BaseModel):
    """The counted quantity of an item at one place."""

    item_id: uuid.UUID
    location_id: uuid.UUID
    on_hand: Quantity = Field(description="As it was shown; refused when it has changed since")
    counted: Quantity
    unit_cost: UnitCost | None = Field(default=None, description="Of what was found")
    note: Line500 | None = None
    also_booked: bool = Field(
        default=False, description="Also when orders lose goods that are kept for them"
    )


class Counted(BaseModel):
    on_hand: Amount


# ---- reports


class StockLevel(BaseModel):
    id: uuid.UUID = Field(description="Of the item")
    code: str
    name: str
    group_name: str
    unit_name: str
    on_hand: Signed
    booked: Amount | None = Field(default=None, description="For orders; only at present")
    missing: Amount | None = Field(default=None, description="What orders still wait for")
    available: Signed | None = Field(default=None, description="On hand − booked − missing")
    expected: Amount | None = Field(default=None, description="Ordered, and not there yet")
    projected: Signed | None = Field(
        default=None, description="Available when all that is expected has come"
    )
    value: Signed | None = Field(default=None, description=_COSTS)
    average_cost: Signed | None = Field(default=None, description=_COSTS)


class StockPage(Page[StockLevel]):
    value: Signed | None = Field(
        default=None, description="Of all items that were found, not only of this page"
    )


class StockMoveDetails(BaseModel):
    id: uuid.UUID
    moved_at: datetime
    lot_id: uuid.UUID
    lot_code: str
    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit_name: str
    location_code: str
    quantity: Signed
    reason: MoveReason
    document_kind: str | None
    document_id: uuid.UUID | None
    document_code: str | None = Field(description="Of the write-off or the purchase order")
    actor_kind: ActorKind
    actor_name: str | None
    balance: Signed | None = Field(description="After it; only for one item or lot")
    value: Signed | None = Field(default=None, description=_COSTS)


class MovementRow(BaseModel):
    reason: MoveReason
    value_in: Amount
    value_out: Amount


class CheckDifference(BaseModel):
    check: Literal[
        "lot_quantity",
        "lot_value",
        "lot_consumed",
        "lot_booked",
        "lot_item",
        "order_booked",
        "order_item",
        "order_status",
        "order_released",
        "purchase_goods",
        "purchase_day",
        "purchase_received",
        "purchase_lot",
        "purchase_status",
        "production_goods",
        "production_status",
        "production_parts",
        "production_item",
        "production_lot",
        "shipment_goods",
        "shipment_order",
    ]
    record_kind: Literal[
        "lot", "customer_order", "purchase_order", "manufacturing_order", "shipment"
    ]
    record_id: uuid.UUID
    name: str
    expected: str | None = Field(description="A quantity; a day for `purchase_day`; or empty")
    found: str | None


class StockCheckResult(BaseModel):
    checked_at: AwareDatetime | None = Field(description="Empty before the first night")
    found: int
    differences: list[CheckDifference] = Field(description="At most the first 100")


class Movement(BaseModel):
    """Value at the start + in − out = value at the end. Without what only changed its place."""

    start: Signed
    end: Signed
    rows: list[MovementRow]
