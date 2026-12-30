"""Endpoints for importing tables (FR-COM-15, 23 to 27)."""

import base64
import binascii
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, StringConstraints

from app.core.access import Access, database, requires_any
from app.core.errors import wrong
from app.core.lists import Listing, Page
from app.modules.imports import service

router = APIRouter(prefix="/api/v1/imports", tags=["imports"])
Db = Annotated[Any, Depends(database)]
# Which of them is needed depends on the kind; the service looks at that.
Importer = Annotated[
    Access,
    Depends(
        requires_any(
            "items:create", "vendors:create", "customers:create", "boms:create", "stock:create"
        )
    ),
]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_FILE: dict[int | str, dict[str, Any]] = {200: {"content": {XLSX: {}}, "description": "A table"}}

Phase = Literal["new", "checking", "checked", "running", "done"]
RowStatus = Literal["created", "changed", "unchanged", "refused"]


class ImportColumn(BaseModel):
    key: str
    title: str = Field(description="As in the template, in English")
    required: bool


class ImportKindInfo(BaseModel):
    columns: list[ImportColumn]
    identifies: str | None = Field(
        description="With this column assigned, the required ones may be missing"
    )


class NewImport(BaseModel):
    kind: Annotated[str, Field(max_length=40)]
    file_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    content: Annotated[str, Field(max_length=7_000_000)] = Field(description="Base64")


class ImportJob(BaseModel):
    id: uuid.UUID
    kind: str
    file_name: str
    sheet: str | None = Field(description="That was read, of an Excel file")
    header: list[str]
    first_rows: list[list[str]]
    mapping: list[str | None] = Field(description="For each column of the file: what it is")
    create_missing: bool
    phase: Phase
    groups: int = Field(description="Rows that belong together count once")
    position: int = Field(description="How many of them are done in this phase")
    counts: dict[str, int] = Field(description="Rows by status; `open`: not done yet")
    warnings: int
    created_at: datetime


class CheckRequest(BaseModel):
    mapping: Annotated[list[Annotated[str, Field(max_length=40)] | None], Field(max_length=60)]
    create_missing: bool = Field(default=False, description="Groups and units of items")


class RowProblem(BaseModel):
    column: str | None
    message_key: str
    details: dict[str, str | int]
    warning: bool = Field(description="It does not keep the row out")


class ImportRow(BaseModel):
    line: int
    cells: list[str]
    status: RowStatus | None
    record_code: str | None
    record_name: str | None
    problems: list[RowProblem]


Texts = Annotated[
    dict[Annotated[str, Field(max_length=100)], Annotated[str, Field(max_length=500)]],
    Field(max_length=300),
]
Title = Annotated[str, Field(max_length=100)]


class ResultWords(BaseModel):
    """The texts of the file, in the language of the page."""

    number: Title
    result: Title
    reason: Title
    statuses: Texts
    messages: Texts


def _shown(view: service.JobView) -> ImportJob:
    job = view.job
    known = {name: getattr(job, name) for name in ImportJob.model_fields if hasattr(job, name)}
    return ImportJob(
        **known,
        counts=dict(view.counts),
        warnings=view.warnings,
        first_rows=[list(row) for row in view.first_rows],
    )


def _file(name: str, content: bytes) -> Response:
    headers = {"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"}
    return Response(content, media_type=XLSX, headers=headers)


@router.get("/kinds/{kind}", operation_id="getImportKind")
async def get_kind(kind: str, actor: Importer) -> ImportKindInfo:
    found = service.kind_for(actor, kind)
    return ImportKindInfo(
        columns=[
            ImportColumn(key=one.key, title=one.titles[0], required=one.required)
            for one in found.columns
        ],
        identifies=found.identifies,
    )


@router.get(
    "/kinds/{kind}/template",
    operation_id="getImportTemplate",
    response_class=Response,
    responses=_FILE,
)
async def get_template(kind: str, actor: Importer) -> Response:
    return _file(f"{kind}.xlsx", service.template(actor, kind))


@router.post("", operation_id="createImport", status_code=201)
async def create_import(body: NewImport, actor: Importer, db: Db) -> ImportJob:
    """Reads the file. Nothing but the table itself is kept, and that for 30 days."""
    try:
        content = base64.b64decode(body.content, validate=True)
    except binascii.Error:
        raise wrong("content", "file_unreadable") from None
    return _shown(await service.create(db, actor, body.kind, body.file_name, content))


@router.get("/{job_id}", operation_id="getImport")
async def get_import(job_id: uuid.UUID, actor: Importer, db: Db) -> ImportJob:
    return _shown(await service.get(db, actor, job_id))


@router.get("/{job_id}/rows", operation_id="listImportRows")
async def list_rows(
    job_id: uuid.UUID,
    actor: Importer,
    db: Db,
    listing: Listing,
    status: RowStatus | Literal["warning"] | None = None,
) -> Page[ImportRow]:
    _, rows, total, more = await service.list_rows(db, actor, job_id, listing, status)
    return Page(
        items=[
            ImportRow(
                line=row.line,
                cells=row.cells,
                status=_status(row.status),
                record_code=row.record_code,
                record_name=row.record_name,
                problems=[RowProblem(**one) for one in row.problems],
            )
            for row in rows
        ],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


def _status(status: str | None) -> Any:
    return status


@router.post("/{job_id}/check", operation_id="checkImport")
async def check(job_id: uuid.UUID, body: CheckRequest, actor: Importer, db: Db) -> ImportJob:
    """Begins to check all rows, without writing anything; `step` does it."""
    return _shown(await service.begin_check(db, actor, job_id, body.mapping, body.create_missing))


@router.post("/{job_id}/run", operation_id="runImport")
async def run(job_id: uuid.UUID, actor: Importer, db: Db) -> ImportJob:
    """Begins to write the rows that the check has found nothing wrong with."""
    return _shown(await service.begin_run(db, actor, job_id))


@router.post("/{job_id}/step", operation_id="stepImport")
async def step(job_id: uuid.UUID, actor: Importer, db: Db) -> ImportJob:
    """The next rows, for about a second. Again and again until the phase is over."""
    return _shown(await service.step(db, actor, job_id))


@router.post(
    "/{job_id}/result",
    operation_id="getImportResult",
    response_class=Response,
    responses=_FILE,
)
async def result(job_id: uuid.UUID, body: ResultWords, actor: Importer, db: Db) -> Response:
    """The table again, with the numbers of the records and what was wrong."""
    words = service.Words(**body.model_dump())
    return _file("result.xlsx", await service.result(db, actor, job_id, words))
