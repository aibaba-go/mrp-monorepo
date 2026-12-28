"""Endpoints of the action log (FR-IAM-22)."""

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal, get_args

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from app.core.access import Access, database, requires
from app.core.action_log import Action
from app.core.lists import Listing, Page
from app.core.permissions import RecordKind
from app.modules.history import service

router = APIRouter(prefix="/api/v1/action-log", tags=["action-log"])
Db = Annotated[Any, Depends(database)]
Reader = Annotated[Access, Depends(requires("members", "read"))]


# Far enough from the ends of the calendar for time zones and "the day after".
Day = Annotated[date, Field(ge=date(1900, 1, 1), le=date(2999, 12, 31))]


_ACTIONS = frozenset(get_args(Action.__value__))
# After going back to an earlier version the log may have actions that it does not know yet.
KnownAction = Annotated[Action, BeforeValidator(lambda a: a if a in _ACTIONS else "update")]


class LogEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    at: datetime
    actor_kind: Literal["member", "operator", "system"]
    actor_name: str | None = Field(description="Empty for operators of the platform")
    action: KnownAction
    record_kind: RecordKind
    record_id: uuid.UUID
    record_name: str = Field(description="preset:<code> for a preset role that has no own name")
    changes: dict[str, Any] | None = Field(
        description="Field: [old, new]; null where the values are not shown"
    )
    ip: str | None


class PersonInLog(BaseModel):
    id: uuid.UUID
    name: str


@router.get("", operation_id="listActionLog")
async def list_action_log(
    reader: Reader,
    db: Db,
    listing: Listing,
    actor: Annotated[
        str | None, Query(max_length=40, description='ID of a person, "operator" or "system"')
    ] = None,
    action: Action | None = None,
    kind: RecordKind | None = None,
    since: Day | None = None,
    until: Annotated[Day | None, Query(description="This day included")] = None,
) -> Page[LogEntry]:
    wanted = service.LogFilter(actor, action, kind, since, until)
    rows, total, more = await service.read_log(db, reader, listing, wanted)
    return Page(
        items=[LogEntry.model_validate(row) for row in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.get("/people", operation_id="listPeopleInLog")
async def list_people(reader: Reader, db: Db) -> list[PersonInLog]:
    return [
        PersonInLog(id=row.actor_id, name=row.actor_name or "")
        for row in await service.people(db, reader)
    ]
