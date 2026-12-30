"""Customers from a table (FR-COM-15, 25)."""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select

from app.core.errors import AppError
from app.core.import_parties import CONTACT_COLUMNS, PARTY_COLUMNS, choices, contact_of
from app.core.importing import (
    NOTHING,
    Column,
    Importing,
    ImportKind,
    Outcome,
    Problem,
    Refused,
    Row,
    one_of,
    refusal,
    renamed,
    typed,
    values_of,
)
from app.modules.crm import schemas, service
from app.modules.crm.models import Customer
from app.modules.identity import service as identity

_ADDRESS = ("recipient", "line1", "line2", "district", "province", "postcode")
_SKIP = (
    *(column.key for column in CONTACT_COLUMNS),
    *(f"address_{name}" for name in _ADDRESS),
    "manager",
)
_STATUS = {
    "no contact": "no_contact",
    "no contact yet": "no_contact",
    "no interest": "no_interest",
    "interested": "interested",
    "regular": "regular",
    "regular customer": "regular",
}
_LANGUAGE = {"thai": "th", "ไทย": "th", "english": "en", "อังกฤษ": "en", "th": "th", "en": "en"}


def _address_of(row: Row, country: str) -> dict[str, Any] | None:
    """Where invoices go."""
    cells = {name: row.cells.get(f"address_{name}", "") for name in _ADDRESS}
    cells = {name: cell for name, cell in cells.items() if cell and cell != NOTHING}
    if not cells:
        return None
    try:
        known = {"kind": "billing", "country": country}
        found = typed(schemas.Address, Row(row.line, cells), known=known)
    except Refused as error:
        raise renamed(error, lambda name: f"address_{name}") from None
    return values_of(schemas.Address(**found))


async def _manager(on: Importing, row: Row) -> dict[str, uuid.UUID | None]:
    cell = row.cells.get("manager")
    if not cell:
        return {}
    if cell == NOTHING:
        return {"manager_id": None}
    async with on.database.begin() as db:
        members = await identity.member_names(db)
    same = [one for one in members if one.active and one.name.lower() == cell.lower()]
    return {"manager_id": one_of(row, "manager", same).id}


async def save(on: Importing, rows: Sequence[Row]) -> Outcome:
    [row] = rows
    code, name = row.cells.get("code"), row.cells.get("name")
    warnings: list[tuple[int, Problem]] = []
    async with on.database.begin() as db:
        known = None
        if code:
            found = await db.execute(select(Customer).where(Customer.code == code))
            known = found.scalar_one_or_none()
        if on.planned == "created":
            known = None  # made since by somebody: refused, not replaced; by this row: the same
        if known is None and name:
            same = select(Customer).where(
                func.lower(Customer.name) == name.lower(), Customer.deleted_at.is_(None)
            )
            for one in (await db.execute(same.limit(1))).scalars():
                details = {"record": f"{one.code} {one.name}"}
                warnings.append((row.line, Problem("name", "error.same_name", details)))
    if known is not None and known.deleted_at is not None:
        raise Refused([(row.line, Problem("code", "error.record_deleted"))])
    try:
        values = typed(
            schemas.CustomerChange if known else schemas.NewCustomer,
            row,
            numbers=("payment_days", "discount"),
            percents=("discount",),
            choices=choices() | {"status": _STATUS, "language": _LANGUAGE},
            skip=_SKIP,
            known=await _manager(on, row),
        )
        country = values.get("country") or (known.country if known else "TH")
        if known is None:
            contact, address = contact_of(row), _address_of(row, country)
            full = values_of(schemas.NewCustomer(**values))
            if "manager_id" not in values:
                full["manager_id"] = on.actor.membership_id
            full["contacts"] = [contact] if contact else []
            full["addresses"] = [address] if address else []
            view = await service.create_customer(on.database, on.submission(), full)
            return Outcome("created", view.customer.code, view.customer.name, warnings)
        present = await service.get_customer(on.database, known.id)
        # what is there already was written by somebody, and a row has only one of each
        if not present.contacts and (contact := contact_of(row)):
            values["contacts"] = [contact]
        if not present.addresses and (address := _address_of(row, country)):
            values["addresses"] = [address]
        before = known.version
        view = await service.update_customer(on.database, known.id, before, values)
        done = "unchanged" if view.customer.version == before else "changed"
        return Outcome(done, view.customer.code, view.customer.name)
    except AppError as error:
        raise refusal(error, row.line, {"manager_id": "manager"}) from None


CUSTOMERS = ImportKind(
    name="customers",
    resource="customers",
    columns=(
        *PARTY_COLUMNS,
        Column("discount", ("Discount", "Usual discount", "ส่วนลด")),
        Column("language", ("Language", "Language of documents")),
        Column("status", ("Status", "สถานะ")),
        Column("manager", ("Account manager",)),
        Column("address_recipient", ("Company or person", "Recipient")),
        Column("address_line1", ("Address", "Address line 1", "ที่อยู่")),
        Column("address_line2", ("Address, second line", "Address line 2")),
        Column("address_district", ("District", "City", "อำเภอ", "เขต")),
        Column("address_province", ("Province", "จังหวัด")),
        Column("address_postcode", ("Postcode", "Postal code", "ZIP", "รหัสไปรษณีย์")),
        *CONTACT_COLUMNS,
        Column("notes", ("Notes", "Free text", "Remarks", "หมายเหตุ")),
    ),
    save=save,
)
