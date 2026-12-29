"""Endpoints for customers, their contacts and interactions (FR-CRM)."""

import uuid
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.core.access import Access, database, requires
from app.core.lists import Listing, Page
from app.core.once import Submission, submission
from app.core.parties import Contact
from app.core.versions import based_on
from app.modules.crm import inquiries, schemas, service

router = APIRouter(prefix="/api/v1", tags=["crm"])
Db = Annotated[Any, Depends(database)]
BasedOn = Annotated[int, Depends(based_on)]
Sent = Annotated[Submission, Depends(submission)]
Reader = Annotated[Access, Depends(requires("customers", "read"))]
Creator = Annotated[Access, Depends(requires("customers", "create"))]
Editor = Annotated[Access, Depends(requires("customers", "update"))]
Remover = Annotated[Access, Depends(requires("customers", "delete"))]
InquiryReader = Annotated[Access, Depends(requires("inquiries", "read"))]
InquiryCreator = Annotated[Access, Depends(requires("inquiries", "create"))]
InquiryEditor = Annotated[Access, Depends(requires("inquiries", "update"))]
InquiryRemover = Annotated[Access, Depends(requires("inquiries", "delete"))]


def _sent(body: BaseModel) -> dict[str, Any]:
    """Only what was sent, with the parts as dictionaries."""
    values = {name: value for name, value in body if name in body.model_fields_set}
    return _with_parts(values)


def _with_parts(values: dict[str, Any]) -> dict[str, Any]:
    for name in ("addresses", "contacts", "lines"):
        if name in values:
            values[name] = [dict(part) for part in values[name]]
    return values


def _summary(view: service.CustomerView) -> dict[str, Any]:
    customer = view.customer
    own = {
        name: getattr(customer, name)
        for name in schemas.CustomerDetails.model_fields
        if hasattr(customer, name)
    }
    return own | {
        "manager_name": view.manager_name,
        "is_due": view.is_due,
        "deleted": customer.deleted_at is not None,
    }


def _customer(view: service.CustomerView) -> schemas.CustomerDetails:
    return schemas.CustomerDetails(
        **_summary(view),
        addresses=[schemas.Address.model_validate(address) for address in view.addresses],
        contacts=[Contact.model_validate(contact) for contact in view.contacts],
    )


@router.get("/customers", operation_id="listCustomers")
async def list_customers(
    reader: Reader,
    db: Db,
    listing: Listing,
    status: schemas.Status | None = None,
    manager_id: uuid.UUID | None = None,
    due: Annotated[bool, Query(description="The next contact is today or was before")] = False,
    mine: Annotated[bool, Query(description="Also those that nobody looks after")] = False,
    name: Annotated[str | None, Query(max_length=200, description="Just this one")] = None,
    deleted: bool = False,
) -> Page[schemas.CustomerInList]:
    wanted = service.CustomerFilter(status, manager_id, due, mine, name, deleted)
    rows, total, more = await service.list_customers(db, reader, listing, wanted)
    return Page(
        items=[schemas.CustomerInList(**_summary(v), last_note=v.last_note) for v in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.post("/customers", operation_id="createCustomer", status_code=201)
async def create_customer(
    body: schemas.NewCustomer, actor: Creator, sent: Sent, db: Db
) -> schemas.CustomerDetails:
    values = _with_parts(dict(body))
    if "manager_id" not in body.model_fields_set:
        values["manager_id"] = actor.membership_id
    return _customer(await service.create_customer(db, sent, values))


@router.get("/customer-contacts", operation_id="listCustomerContacts")
async def list_contacts(reader: Reader, db: Db, listing: Listing) -> Page[schemas.ContactInList]:
    rows, total, more = await service.list_contacts(db, listing)
    return Page(
        items=[
            schemas.ContactInList(
                id=contact.id,
                name=contact.name,
                job_title=contact.job_title,
                phone=contact.phone,
                email=contact.email,
                customer_id=customer.id,
                customer_code=customer.code,
                customer_name=customer.name,
            )
            for contact, customer in rows
        ],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.get("/customer-managers", operation_id="listCustomerManagers")
async def list_managers(reader: Reader, db: Db) -> list[schemas.Manager]:
    return [
        schemas.Manager(id=member.id, name=member.name, active=member.active)
        for member in await service.list_managers(db)
    ]


@router.get("/customers/{customer_id}", operation_id="getCustomer")
async def get_customer(customer_id: uuid.UUID, reader: Reader, db: Db) -> schemas.CustomerDetails:
    return _customer(await service.get_customer(db, customer_id))


@router.patch("/customers/{customer_id}", operation_id="updateCustomer")
async def update_customer(
    customer_id: uuid.UUID, body: schemas.CustomerChange, actor: Editor, version: BasedOn, db: Db
) -> schemas.CustomerDetails:
    return _customer(await service.update_customer(db, customer_id, version, _sent(body)))


@router.delete("/customers/{customer_id}", operation_id="deleteCustomer", status_code=204)
async def delete_customer(customer_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db) -> None:
    await service.delete_customer(db, customer_id, version)


@router.post("/customers/{customer_id}/restore", operation_id="restoreCustomer")
async def restore_customer(
    customer_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db
) -> schemas.CustomerDetails:
    return _customer(await service.restore_customer(db, customer_id, version))


# ---- interactions; the answers to changes are the customer, whose dates change with them


@router.get("/customers/{customer_id}/interactions", operation_id="listInteractions")
async def list_interactions(
    customer_id: uuid.UUID, reader: Reader, db: Db, listing: Listing
) -> Page[schemas.Interaction]:
    rows, total, more = await service.list_interactions(db, customer_id, listing)
    return Page(
        items=[schemas.Interaction.model_validate(row) for row in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.post(
    "/customers/{customer_id}/interactions", operation_id="createInteraction", status_code=201
)
async def create_interaction(
    customer_id: uuid.UUID, body: schemas.NewInteraction, actor: Editor, sent: Sent, db: Db
) -> schemas.CustomerDetails:
    return _customer(await service.create_interaction(db, customer_id, sent, _sent(body)))


@router.get("/interactions/{interaction_id}", operation_id="getInteraction")
async def get_interaction(interaction_id: uuid.UUID, reader: Reader, db: Db) -> schemas.Interaction:
    return schemas.Interaction.model_validate(await service.get_interaction(db, interaction_id))


@router.patch("/interactions/{interaction_id}", operation_id="updateInteraction")
async def update_interaction(
    interaction_id: uuid.UUID,
    body: schemas.InteractionChange,
    actor: Editor,
    version: BasedOn,
    db: Db,
) -> schemas.CustomerDetails:
    return _customer(await service.update_interaction(db, interaction_id, version, _sent(body)))


@router.delete("/interactions/{interaction_id}", operation_id="deleteInteraction")
async def delete_interaction(
    interaction_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db
) -> schemas.CustomerDetails:
    return _customer(await service.delete_interaction(db, interaction_id, version))


# ---- inquiries


def _inquiry_summary(view: inquiries.InquiryView) -> dict[str, Any]:
    inquiry = view.inquiry
    own = {
        name: getattr(inquiry, name)
        for name in schemas.InquiryDetails.model_fields
        if hasattr(inquiry, name)
    }
    return own | {
        "customer_code": view.customer.code,
        "customer_name": view.customer.name,
        "manager_name": view.manager_name,
        "deleted": inquiry.deleted_at is not None,
    }


def _inquiry(view: inquiries.InquiryView) -> schemas.InquiryDetails:
    lines = [
        schemas.InquiryLine(
            id=one.line.id,
            requirement=one.line.requirement,
            item_id=one.line.item_id,
            item_code=one.item.code if one.item else None,
            item_name=one.item.name if one.item else None,
            item_state=cast(Any, one.item.state) if one.item else None,
            item_source=cast(Any, one.item.source) if one.item else None,
            unit_id=one.line.unit_id,
            unit_name=one.unit_name,
            quantities=one.line.quantities,
        )
        for one in view.lines
    ]
    return schemas.InquiryDetails(**_inquiry_summary(view), lines=lines)


@router.get("/inquiries", operation_id="listInquiries")
async def list_inquiries(
    reader: InquiryReader,
    db: Db,
    listing: Listing,
    status: schemas.InquiryStatus | None = None,
    manager_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    deleted: bool = False,
) -> Page[schemas.InquirySummary]:
    wanted = inquiries.InquiryFilter(status, manager_id, customer_id, deleted)
    rows, total, more = await inquiries.list_page(db, listing, wanted)
    return Page(
        items=[schemas.InquirySummary(**_inquiry_summary(view)) for view in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.post("/inquiries", operation_id="createInquiry", status_code=201)
async def create_inquiry(
    body: schemas.NewInquiry, actor: InquiryCreator, sent: Sent, db: Db
) -> schemas.InquiryDetails:
    values = _with_parts(dict(body))
    if "manager_id" not in body.model_fields_set:
        values["manager_id"] = actor.membership_id
    return _inquiry(await inquiries.create(db, sent, values))


@router.get("/inquiries/{inquiry_id}", operation_id="getInquiry")
async def get_inquiry(
    inquiry_id: uuid.UUID, reader: InquiryReader, db: Db
) -> schemas.InquiryDetails:
    return _inquiry(await inquiries.get(db, inquiry_id))


@router.patch("/inquiries/{inquiry_id}", operation_id="updateInquiry")
async def update_inquiry(
    inquiry_id: uuid.UUID,
    body: schemas.InquiryChange,
    actor: InquiryEditor,
    version: BasedOn,
    db: Db,
) -> schemas.InquiryDetails:
    return _inquiry(await inquiries.update(db, inquiry_id, version, _sent(body)))


@router.delete("/inquiries/{inquiry_id}", operation_id="deleteInquiry", status_code=204)
async def delete_inquiry(
    inquiry_id: uuid.UUID, actor: InquiryRemover, version: BasedOn, db: Db
) -> None:
    await inquiries.delete(db, inquiry_id, version)


@router.post("/inquiries/{inquiry_id}/restore", operation_id="restoreInquiry")
async def restore_inquiry(
    inquiry_id: uuid.UUID, actor: InquiryRemover, version: BasedOn, db: Db
) -> schemas.InquiryDetails:
    return _inquiry(await inquiries.restore(db, inquiry_id, version))
