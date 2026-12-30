"""Vendors and purchase terms from tables (FR-COM-15, 25)."""

from collections.abc import Sequence
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.import_parties import CONTACT_COLUMNS, PARTY_COLUMNS, choices, contact_of
from app.core.importing import (
    NOTHING,
    Cells,
    Column,
    Importing,
    ImportKind,
    Outcome,
    Problem,
    Refused,
    Row,
    one_of,
    refusal,
    typed,
    values_of,
)
from app.modules.items import service as items
from app.modules.purchasing import repository, schemas, service
from app.modules.purchasing.models import Vendor

_CONTACT = tuple(column.key for column in CONTACT_COLUMNS)


async def _vendors_called(db: AsyncSession, text: str) -> Sequence[Vendor]:
    present = select(Vendor).where(Vendor.deleted_at.is_(None))
    by_code = (await db.execute(present.where(Vendor.code == text))).scalars().all()
    if by_code:
        return by_code
    same = present.where(func.lower(Vendor.name) == text.lower()).limit(2)
    return (await db.execute(same)).scalars().all()


async def save_vendor(on: Importing, rows: Sequence[Row]) -> Outcome:
    [row] = rows
    code, name = row.cells.get("code"), row.cells.get("name")
    warnings: list[tuple[int, Problem]] = []
    async with on.database.begin() as db:
        known = None
        if code:
            found = await db.execute(select(Vendor).where(Vendor.code == code))
            known = found.scalar_one_or_none()
        if on.planned == "created":
            known = None  # made since by somebody: refused, not replaced; by this row: the same
        if known is None and name:
            for one in await _vendors_called(db, name):
                details = {"record": f"{one.code} {one.name}"}
                warnings.append((row.line, Problem("name", "error.same_name", details)))
    if known is not None and known.deleted_at is not None:
        raise Refused([(row.line, Problem("code", "error.record_deleted"))])
    try:
        values = typed(
            schemas.VendorChange if known else schemas.NewVendor,
            row,
            numbers=("payment_days", "lead_time_days"),
            choices=choices(),
            skip=_CONTACT,
        )
        if known is None:
            full = values_of(schemas.NewVendor(**values))
            contact = contact_of(row)
            full["contacts"] = [contact] if contact else []
            view = await service.create_vendor(on.database, on.submission(), full)
            return Outcome("created", view.vendor.code, view.vendor.name, warnings)
        present = await service.get_vendor(on.database, known.id)
        if not present.contacts and (contact := contact_of(row)):
            values["contacts"] = [contact]
        before = known.version
        view = await service.update_vendor(on.database, known.id, before, values)
        done = "unchanged" if view.vendor.version == before else "changed"
        return Outcome(done, view.vendor.code, view.vendor.name)
    except AppError as error:
        raise refusal(error, row.line) from None


VENDORS = ImportKind(
    name="vendors",
    resource="vendors",
    columns=(
        *PARTY_COLUMNS,
        Column("lead_time_days", ("Lead time", "Lead time (days)")),
        Column("address_line1", ("Address", "Address line 1", "ที่อยู่")),
        Column("address_line2", ("Address, second line", "Address line 2")),
        Column("district", ("District", "City", "อำเภอ", "เขต")),
        Column("province", ("Province", "จังหวัด")),
        Column("postcode", ("Postcode", "Postal code", "ZIP", "รหัสไปรษณีย์")),
        *CONTACT_COLUMNS,
        Column("notes", ("Notes", "Free text", "Remarks", "หมายเหตุ")),
    ),
    save=save_vendor,
)


# ---- purchase terms


def _smallest(cells: Cells) -> Decimal | None:
    """The quantity from which on a price counts; None: not a number, which `typed` reports."""
    cell = cells.get("min_quantity", "").replace(",", "")
    try:
        return Decimal(0 if cell in ("", NOTHING) else cell).normalize()
    except InvalidOperation:
        return None


async def _same_terms(db: AsyncSession, rows: Sequence[Cells]) -> list[str]:
    """Which rows are about the same price, whether they give names or numbers."""
    parts = await items.items_by_text(db, {cells.get("item", "") for cells in rows})
    vendors: dict[str, Sequence[Vendor]] = {}
    for text in {cells.get("vendor", "") for cells in rows}:
        vendors[text] = await _vendors_called(db, text) if text else []
    keys: list[str] = []
    for cells in rows:
        item, vendor = parts[cells.get("item", "")], vendors[cells.get("vendor", "")]
        smallest = _smallest(cells)
        known = len(item) == len(vendor) == 1 and smallest is not None
        keys.append(f"{item[0].id} {vendor[0].id} {smallest}" if known else "")
    return keys


async def save_term(on: Importing, rows: Sequence[Row]) -> Outcome:
    [row] = rows
    missing = [name for name in ("item", "vendor") if not row.cells.get(name)]
    if missing:
        raise Refused([(row.line, Problem(name, "error.cell_required")) for name in missing])
    async with on.database.begin() as db:
        item = one_of(row, "item", await items.items_called(db, row.cells["item"]))
        vendor = one_of(row, "vendor", await _vendors_called(db, row.cells["vendor"]))
        terms = [one[0] for one in await repository.terms_of_item(db, item.id)]
    terms = [one for one in terms if one.vendor_id == vendor.id]
    if "min_quantity" in row.cells:  # then it says which price is meant; empty: from the first on
        terms = [one for one in terms if one.min_quantity == _smallest(row.cells)]
    if on.planned == "created":
        terms = []  # never what somebody has made since the check
    if len(terms) > 1:
        details = {"value": f"{item.code} – {vendor.name}"}
        raise Refused([(row.line, Problem("min_quantity", "error.several", details))])
    try:
        values = typed(
            schemas.TermChange if terms else schemas.NewTerm,
            row,
            numbers=("price", "lead_time_days", "min_quantity", "conversion", "priority"),
            switches=("whole_units_only",),
            skip=("item", "vendor"),
            known=None if terms else {"item_id": item.id, "vendor_id": vendor.id},
        )
        name = f"{item.name} – {vendor.name}"
        if terms:
            before = terms[0].version
            changed = await service.update_term(on.database, on.actor, terms[0].id, before, values)
            done = "unchanged" if changed.term.version == before else "changed"
            return Outcome(done, item.code, name)
        full = values_of(schemas.NewTerm(**values))
        await service.create_term(on.database, on.actor, on.submission(), full)
        return Outcome("created", item.code, name)
    except AppError as error:
        raise refusal(error, row.line, {"item_id": "item", "vendor_id": "vendor"}) from None


TERMS = ImportKind(
    name="purchase-terms",
    resource="vendors",
    columns=(
        Column("item", ("Item", "Item number", "Part No.", "Part number"), True),
        Column("vendor", ("Vendor", "Vendor name", "Vendor number", "Supplier"), True),
        Column("price", ("Purchase price", "Price", "ราคา"), True),
        Column("vendor_part_no", ("Part no. of the vendor", "Vendor part No.")),
        Column("lead_time_days", ("Lead time", "Lead time (days)")),
        Column("min_quantity", ("Smallest order", "Minimum quantity", "Min. quantity")),
        Column("vendor_unit", ("Unit of the vendor", "Vendor unit")),
        Column("conversion", ("Units in one", "Conversion", "UoM conversion rate")),
        Column("whole_units_only", ("Whole units only",)),
        Column("priority", ("Priority",)),
    ),
    save=save_term,
    identifies=None,
    same=_same_terms,
)
