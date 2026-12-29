"""Lists that grow: page, order and search on the server (FR-COM-01).

An endpoint takes `Listing` plus its own typed filters as query parameters, builds a SELECT with
the filters, and gives it to `read_page`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Query
from pydantic import BaseModel
from sqlalchemy import ColumnElement, Select, and_, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.core.errors import AppError
from app.domain import search

COUNT_LIMIT = 100_000

type Column = ColumnElement[Any] | InstrumentedAttribute[Any]


@dataclass(frozen=True)
class ListQuery:
    page: int
    page_size: int
    sort: str | None
    q: str | None


def _list_query(
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
    sort: Annotated[str | None, Query(max_length=50, description="-name: descending")] = None,
    q: Annotated[str | None, Query(max_length=200, description="BR-GEN-012")] = None,
) -> ListQuery:
    return ListQuery(page, page_size, sort, q)


Listing = Annotated[ListQuery, Depends(_list_query)]


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int
    more: bool  # there are more than `total`


async def read_page(
    db: AsyncSession,
    statement: Select[*tuple[Any, ...]],
    query: ListQuery,
    *,
    sortable: Mapping[str, Column],
    default_sort: str,
    searched: Sequence[Column],
    row_id: Column,
) -> tuple[Sequence[Any], int, bool]:
    """(rows, total, whether there are more than that). `row_id` comes last in the order, so
    pages never overlap (AC-COM-02)."""
    node = search.parse((query.q or "").replace("\0", ""))  # no text in the database has it
    if node is not None:
        statement = statement.where(search_condition(node, searched))
    sort = query.sort or default_sort
    column = sortable.get(sort.removeprefix("-"))
    if column is None:
        raise AppError(422, "validation_error", "error.validation", ["sort"])
    limited = statement.with_only_columns(row_id).order_by(None).limit(COUNT_LIMIT + 1).subquery()
    count = (await db.execute(select(func.count()).select_from(limited))).scalar_one()
    order = [column, row_id]
    if sort.startswith("-"):
        order = [c.desc() for c in order]
    rows = await db.execute(
        statement.order_by(*order).limit(query.page_size).offset((query.page - 1) * query.page_size)
    )
    return rows.all(), min(count, COUNT_LIMIT), count > COUNT_LIMIT


def search_condition(node: search.Node, columns: Sequence[Column]) -> ColumnElement[bool]:
    """A word counts as found when one of the columns contains it."""
    texts = [func.coalesce(column, "") for column in columns]
    match node:
        case search.Word(text):
            pattern = "%" + text.replace("\\", "\\\\") + "%"
            return or_(*(column.ilike(pattern, escape="\\") for column in texts))
        case search.Empty():
            return and_(*(column == "" for column in texts))
        case search.Not(part):
            return not_(search_condition(part, columns))
        case search.All(parts):
            return and_(*(search_condition(part, columns) for part in parts))
        case search.OneOf(parts):
            return or_(*(search_condition(part, columns) for part in parts))
