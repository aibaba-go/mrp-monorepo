"""Endpoints for vendors and purchase terms (FR-VEN, FR-ITM-07)."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.access import Access, database, requires
from app.core.lists import Listing, Page
from app.core.once import Submission, submission
from app.core.parties import Contact
from app.core.versions import based_on
from app.modules.purchasing import schemas, service
from app.modules.purchasing.models import Vendor

router = APIRouter(prefix="/api/v1", tags=["purchasing"])
Db = Annotated[Any, Depends(database)]
BasedOn = Annotated[int, Depends(based_on)]
Sent = Annotated[Submission, Depends(submission)]
Reader = Annotated[Access, Depends(requires("vendors", "read"))]
Creator = Annotated[Access, Depends(requires("vendors", "create"))]
Editor = Annotated[Access, Depends(requires("vendors", "update"))]
Remover = Annotated[Access, Depends(requires("vendors", "delete"))]


def _fields(kind: type[schemas.VendorSummary], vendor: Vendor) -> dict[str, Any]:
    known = {name: getattr(vendor, name) for name in kind.model_fields if hasattr(vendor, name)}
    return known | {"deleted": vendor.deleted_at is not None}


def _vendor(view: service.VendorView) -> schemas.VendorDetails:
    contacts = [Contact.model_validate(contact) for contact in view.contacts]
    return schemas.VendorDetails(**_fields(schemas.VendorDetails, view.vendor), contacts=contacts)


@router.get("/vendors", operation_id="listVendors")
async def list_vendors(
    reader: Reader, db: Db, listing: Listing, deleted: bool = False
) -> Page[schemas.VendorSummary]:
    rows, total, more = await service.list_vendors(db, listing, deleted=deleted)
    return Page(
        items=[schemas.VendorSummary(**_fields(schemas.VendorSummary, v)) for v in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.post("/vendors", operation_id="createVendor", status_code=201)
async def create_vendor(
    body: schemas.NewVendor, actor: Creator, sent: Sent, db: Db
) -> schemas.VendorDetails:
    return _vendor(await service.create_vendor(db, sent, body.model_dump()))


@router.get("/vendors/{vendor_id}", operation_id="getVendor")
async def get_vendor(vendor_id: uuid.UUID, reader: Reader, db: Db) -> schemas.VendorDetails:
    return _vendor(await service.get_vendor(db, vendor_id))


@router.patch("/vendors/{vendor_id}", operation_id="updateVendor")
async def update_vendor(
    vendor_id: uuid.UUID, body: schemas.VendorChange, actor: Editor, version: BasedOn, db: Db
) -> schemas.VendorDetails:
    values = body.model_dump(exclude_unset=True)
    if "contacts" in values:  # with their empty fields, too
        values["contacts"] = [contact.model_dump() for contact in body.contacts]
    return _vendor(await service.update_vendor(db, vendor_id, version, values))


@router.delete("/vendors/{vendor_id}", operation_id="deleteVendor", status_code=204)
async def delete_vendor(vendor_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db) -> None:
    await service.delete_vendor(db, vendor_id, version)


@router.post("/vendors/{vendor_id}/restore", operation_id="restoreVendor")
async def restore_vendor(
    vendor_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db
) -> schemas.VendorDetails:
    return _vendor(await service.restore_vendor(db, vendor_id, version))


# ---- purchase terms; `dict(body)`, as `model_dump` would make text of the numbers


def _term(view: service.TermView, reader: Access) -> schemas.Term:
    """A price that the reader may not see is not in the answer at all (FR-VEN-09); therefore the
    endpoints have `response_model_exclude_unset`."""
    term = view.term
    known = {name: getattr(term, name) for name in schemas.Term.model_fields if hasattr(term, name)}
    if service.may_see_costs(reader):
        known["price_per_unit"] = view.price_per_unit
    else:
        del known["price"]
    return schemas.Term(
        **known,
        item_code=view.item.code,
        item_name=view.item.name,
        unit_name=view.unit_name,
        vendor_code=view.vendor.code,
        vendor_name=view.vendor.name,
        vendor_lead_time_days=view.vendor.lead_time_days,
        is_best=view.is_best,
    )


@router.get(
    "/items/{item_id}/purchase-terms",
    operation_id="listPurchaseTermsOfItem",
    response_model_exclude_unset=True,
)
async def terms_of_item(item_id: uuid.UUID, reader: Reader, db: Db) -> list[schemas.Term]:
    return [_term(view, reader) for view in await service.terms_of_item(db, reader, item_id)]


@router.get(
    "/vendors/{vendor_id}/purchase-terms",
    operation_id="listPurchaseTermsOfVendor",
    response_model_exclude_unset=True,
)
async def terms_of_vendor(
    vendor_id: uuid.UUID, reader: Reader, db: Db, listing: Listing
) -> Page[schemas.Term]:
    rows, total, more = await service.terms_of_vendor(db, vendor_id, listing)
    return Page(
        items=[_term(view, reader) for view in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.post(
    "/purchase-terms",
    operation_id="createPurchaseTerm",
    status_code=201,
    response_model_exclude_unset=True,
)
async def create_term(body: schemas.NewTerm, actor: Editor, sent: Sent, db: Db) -> schemas.Term:
    return _term(await service.create_term(db, actor, sent, dict(body)), actor)


@router.patch(
    "/purchase-terms/{term_id}",
    operation_id="updatePurchaseTerm",
    response_model_exclude_unset=True,
)
async def update_term(
    term_id: uuid.UUID, body: schemas.TermChange, actor: Editor, version: BasedOn, db: Db
) -> schemas.Term:
    values = {name: value for name, value in body if name in body.model_fields_set}
    return _term(await service.update_term(db, actor, term_id, version, values), actor)


@router.delete("/purchase-terms/{term_id}", operation_id="deletePurchaseTerm", status_code=204)
async def delete_term(term_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db) -> None:
    await service.delete_term(db, term_id, version)
