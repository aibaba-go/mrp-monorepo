"""What customers and vendors have in common: fields, people, and the Thai tax ID."""

from collections.abc import Mapping
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.core.errors import wrong
from app.core.fields import PRINTABLE, Email, Line50, Line100, Name
from app.domain.parties import thai_tax_id_fits


def _blank_is_nothing(value: Any) -> Any:
    return None if isinstance(value, str) and not value.strip() else value


RequiredLine = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=PRINTABLE)
]
PartyName = RequiredLine
OptionalEmail = Annotated[Email | None, BeforeValidator(_blank_is_nothing)]
Country = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]  # ISO 3166
PaymentDays = Annotated[int, Field(ge=0, le=365)]
PaymentFrom = Literal["invoice_date", "end_of_month"]


class Contact(BaseModel):
    """Somebody who works there."""

    model_config = ConfigDict(from_attributes=True)

    name: Name
    job_title: Line100 | None = None
    phone: Line50 | None = None
    email: OptionalEmail = None


CONTACT_FIELDS = ("name", "job_title", "phone", "email")
Contacts = Annotated[list[Contact], Field(max_length=50)]


def settled_tax(party: Mapping[str, Any], sent: Mapping[str, Any]) -> dict[str, Any]:
    """Tax ID and branch checked, and without what has no meaning in the country of the party
    (FR-VEN-02). `sent`: what somebody asks for just now."""
    settled = dict(party)
    if party["country"] != "TH":
        if sent.get("branch_code"):
            raise wrong("branch_code", "not_applicable")
        settled["branch_code"] = None
        return settled
    if party["tax_id"]:
        settled["tax_id"] = party["tax_id"].replace("-", "").replace(" ", "")
        if not thai_tax_id_fits(settled["tax_id"]):
            raise wrong("tax_id", "tax_id_check_digit")
    branch = party["branch_code"]
    if branch and not (len(branch) == 5 and branch.isascii() and branch.isdigit()):
        raise wrong("branch_code")
    return settled
