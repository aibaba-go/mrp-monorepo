"""Requests and responses of the recipes module."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core.actor import ActorKind
from app.core.fields import (
    DECIMAL_TEXT,
    LEFT_OUT,
    PRINTABLE,
    Code,
    Factor,
    Line20,
    Line200,
    Line500,
    Notes,
    Quantity,
)

CenterName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=PRINTABLE)
]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=PRINTABLE)
]
Positive = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=4), *DECIMAL_TEXT]
CenterKind = Literal["work", "wait"]
_COST = "Left out for people who may not see costs"

# ---- work centers


class WorkCenter(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    kind: CenterKind = Field(description="wait: time without a machine, like drying")
    version: int
    hourly_rate: Quantity | None = Field(default=None, description=_COST)


class NewWorkCenter(BaseModel):
    code: Code | None = Field(default=None, description="Empty: the next number")
    name: CenterName
    kind: CenterKind = "work"
    hourly_rate: Quantity | None = None


class WorkCenterChange(BaseModel):
    code: Code = LEFT_OUT
    name: CenterName = LEFT_OUT
    kind: CenterKind = LEFT_OUT
    hourly_rate: Quantity | None = None


# ---- what BOMs and routings have in common


class RecipeSummary(BaseModel):
    id: uuid.UUID
    code: str
    name: str | None = Field(description="Empty: that of the product")
    item_id: uuid.UUID
    item_code: str
    item_name: str
    revision: int = Field(description="Number of the newest version")
    deleted: bool


class RecipeInList(RecipeSummary):
    parts: int = Field(description="Lines of a BOM, or operations of a routing")


class _NewRecipe(BaseModel):
    code: Code | None = Field(default=None, description="Empty: the next number")
    name: Line200 | None = None
    item_id: uuid.UUID = Field(description="The product; it cannot change later")
    notes: Notes | None = None


class _RecipeChange(BaseModel):
    """Only the fields that change."""

    code: Code = LEFT_OUT
    name: Line200 | None = None
    notes: Notes | None = None


class VersionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    number: int
    at: datetime
    actor_kind: ActorKind
    actor_name: str | None


# ---- routings


class _Work(BaseModel):
    """`fixed_cost` and `variable_cost` that are left out stay as they are."""

    work_center_id: uuid.UUID
    description: Description
    setup_minutes: Quantity = Decimal(0)
    cycle_minutes: Quantity = Decimal(0)
    capacity: Positive = Field(default=Decimal(1), description="Pieces in one cycle")
    fixed_cost: Quantity = LEFT_OUT
    variable_cost: Quantity = Field(default=LEFT_OUT, description="Of each cycle")


class OperationIn(_Work):
    id: uuid.UUID | None = Field(default=None, description="Of one that is there already")


Operations = Annotated[list[OperationIn], Field(min_length=1, max_length=100)]


class Operation(BaseModel):
    id: uuid.UUID
    work_center_id: uuid.UUID
    work_center_name: str
    kind: CenterKind
    description: str
    setup_minutes: Quantity
    cycle_minutes: Quantity
    capacity: Quantity
    fixed_cost: Quantity | None = Field(default=None, description=_COST)
    variable_cost: Quantity | None = Field(default=None, description=_COST)


class RoutingDetails(RecipeSummary):
    notes: str | None
    operations: list[Operation]
    version: int = Field(description="Send it back as If-Match with a change")


class NewRouting(_NewRecipe):
    operations: Operations


class RoutingChange(_RecipeChange):
    operations: Operations = LEFT_OUT


class PastOperation(BaseModel):
    work_center_id: uuid.UUID
    work_center_name: str
    kind: CenterKind
    description: str
    setup_minutes: str
    cycle_minutes: str
    capacity: str
    fixed_cost: str | None = Field(default=None, description=_COST)
    variable_cost: str | None = Field(default=None, description=_COST)


class RoutingVersion(VersionSummary):
    operations: list[PastOperation]


# ---- BOMs


class LineIn(BaseModel):
    item_id: uuid.UUID
    quantity: Positive = Field(description="For one piece of the product")
    sub_unit: Line20 | None = Field(default=None, description="Empty: the unit of the item")
    notes: Line500 | None = None
    unit_name: Line20 | None = Field(
        default=None, description="Of an old version: refused if the item has another unit now"
    )


class Line(BaseModel):
    item_id: uuid.UUID
    item_code: str
    item_name: str
    source: Literal["made", "purchased"]
    unit_name: str
    quantity: Quantity
    sub_unit: str | None
    notes: str | None


class RoutingOfBom(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class BomDetails(RecipeSummary):
    notes: str | None
    lines: list[Line]
    routings: list[RoutingOfBom]
    version: int = Field(description="Send it back as If-Match with a change")


Lines = Annotated[list[LineIn], Field(min_length=1, max_length=500)]
RoutingIds = Annotated[list[uuid.UUID], Field(max_length=50)]


class NewBom(_NewRecipe):
    lines: Lines
    routing_ids: RoutingIds = []


class BomChange(_RecipeChange):
    lines: Lines = LEFT_OUT
    routing_ids: RoutingIds = LEFT_OUT


class PastLine(BaseModel):
    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit_name: str
    quantity: str
    sub_unit: str | None
    notes: str | None


class BomVersion(VersionSummary):
    lines: list[PastLine]
    routings: list[RoutingOfBom]


class TreeRow(BaseModel):
    number: str = Field(description="2.1: the first part of the second one")
    level: int
    item_id: uuid.UUID
    item_code: str
    item_name: str
    source: Literal["made", "purchased"]
    unit_name: str
    quantity: Annotated[Decimal, *DECIMAL_TEXT]
    bom_id: uuid.UUID | None = Field(description="The BOM that it is made with")
    bom_code: str | None


class Tree(BaseModel):
    rows: list[TreeRow]
    more: bool = Field(description="Some rows are left out")


class PartReplacement(BaseModel):
    old_item_id: uuid.UUID
    new_item_id: uuid.UUID
    factor: Factor = Field(default=Decimal(1), description="New quantity for 1 stock unit of old")
    bom_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=500)]


class Replaced(BaseModel):
    boms: int = Field(description="How many BOMs had the part")
