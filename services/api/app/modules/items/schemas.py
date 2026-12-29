"""Requests and responses of the items module."""

import uuid
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.core.fields import DECIMAL_TEXT, PRINTABLE, Quantity

Code = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=PRINTABLE)
]
ItemName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=PRINTABLE)
]
UnitName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20, pattern=PRINTABLE)
]


def _or_nothing(value: str) -> str | None:
    return value or None


Barcode = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=20, pattern=r"^[^\x00-\x1f\x7f]*$"),
    AfterValidator(_or_nothing),
]
Notes = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=5000, pattern=r"^[^\x00]*$"),
    AfterValidator(_or_nothing),
]
Source = Literal["made", "purchased"]
State = Literal["draft", "active"]
# The default of a field that was not sent and stays as it is; sending null is refused.
LEFT_OUT: Any = None


# ---- items


class ItemSummary(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    group_id: uuid.UUID
    group_name: str
    unit_id: uuid.UUID
    unit_name: str
    source: Source
    state: State
    is_stocked: bool
    is_sellable: bool
    reorder_point: Quantity | None
    barcode: str | None
    deleted: bool
    selling_price: Quantity | None = Field(
        default=None, description="Left out for people who may not see prices"
    )


class ItemDetails(ItemSummary):
    min_production_quantity: Quantity | None
    separate_order: bool
    notes: str | None
    version: int = Field(description="Send it back as If-Match with a change")


class NewItem(BaseModel):
    code: Code | None = Field(default=None, description="Empty: the next number")
    name: ItemName
    group_id: uuid.UUID
    unit_id: uuid.UUID
    source: Source = "made"
    state: State = "active"
    is_stocked: bool = True
    is_sellable: bool = True
    selling_price: Quantity | None = None
    reorder_point: Quantity | None = Field(default=None, description="Empty: not watched")
    min_production_quantity: Quantity | None = None
    separate_order: bool = False
    barcode: Barcode | None = None
    notes: Notes | None = None


class ItemChange(BaseModel):
    """Only the fields that change."""

    code: Code = LEFT_OUT
    name: ItemName = LEFT_OUT
    group_id: uuid.UUID = LEFT_OUT
    unit_id: uuid.UUID = LEFT_OUT
    source: Source = LEFT_OUT
    state: State = LEFT_OUT
    is_stocked: bool = LEFT_OUT
    is_sellable: bool = LEFT_OUT
    selling_price: Quantity | None = None
    reorder_point: Quantity | None = None
    min_production_quantity: Quantity | None = None
    separate_order: bool = LEFT_OUT
    barcode: Barcode | None = None
    notes: Notes | None = None


# ---- groups


class Group(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    version: int


class NewGroup(BaseModel):
    code: Code | None = Field(default=None, description="Empty: the next number")
    name: ItemName


class GroupChange(BaseModel):
    code: Code = LEFT_OUT
    name: ItemName = LEFT_OUT


# ---- units


class Conversion(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: UnitName
    quantity: Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=8), *DECIMAL_TEXT] = (
        Field(description="So many are 1 of the unit: 1 l = 1000 ml")
    )


class UnitDetails(BaseModel):
    id: uuid.UUID
    name: str
    conversions: list[Conversion]
    version: int


class NewUnit(BaseModel):
    name: UnitName
    conversions: Annotated[list[Conversion], Field(max_length=20)] = []


class UnitChange(BaseModel):
    name: UnitName = LEFT_OUT
    conversions: Annotated[list[Conversion], Field(max_length=20)] = LEFT_OUT
