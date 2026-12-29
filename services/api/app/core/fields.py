"""Types of request fields that several modules use."""

import re
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    Field,
    PlainSerializer,
    StringConstraints,
    WithJsonSchema,
)

PRINTABLE = r"^[^\x00-\x1f\x7f]+$"  # one line

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        max_length=254,
        pattern=r"^[^@\s\x00-\x1f]+@[^@\s\x00-\x1f]+\.[^@\s\x00-\x1f]+$",
    ),
    AfterValidator(str.lower),
]
Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=PRINTABLE),
]
# The rules for a new password are checked in core/credentials.py, which names the reason.
Password = Annotated[str, Field(max_length=1000)]


def plain(value: Decimal) -> str:
    """As it is shown and sent: 70, 0.5, 1000 (BR-GEN-001)."""
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _from_text(value: Any) -> Any:
    # A number of JSON would have been a float on the way here, and floats are not exact.
    if isinstance(value, Decimal) or (
        isinstance(value, str) and re.fullmatch(r"[0-9]+(\.[0-9]+)?", value)
    ):
        return value
    raise ValueError("a number as text, like 12.5")


# Makes a Decimal a text in JSON, in both directions; `Field` says how large and how exact.
DECIMAL_TEXT = (
    BeforeValidator(_from_text),
    PlainSerializer(plain, return_type=str),
    WithJsonSchema({"type": "string", "pattern": r"^[0-9]+(\.[0-9]+)?$", "examples": ["12.5"]}),
)
# From 0, with 4 decimals: quantities and prices of one unit.
Quantity = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=4), *DECIMAL_TEXT]
# Between two units, above 0: 1 l = 1000 ml.
Factor = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=8), *DECIMAL_TEXT]
# Few on purpose: amounts are rounded to the decimals of their currency (A-12).
Currency = Literal["THB", "USD", "EUR", "CNY", "JPY", "SGD", "MYR", "HKD", "GBP", "AUD"]


class InvitationLink(BaseModel):
    link: str = Field(description="Shown only now; it cannot be read again")
    email_sent: bool = Field(description="False: mail is not configured, or it failed")
