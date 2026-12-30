"""Tables of files that people import. They are kept for a month (FR-COM-26)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.tenant_tables import TenantMixin


class ImportJob(TenantMixin, Base):
    __tablename__ = "import_job"
    __table_args__ = (
        Index("ix_import_job_created_at", "tenant_id", "created_at"),
        CheckConstraint("phase IN ('new', 'checking', 'checked', 'running', 'done')", name="phase"),
    )
    needs_record = False  # what it changes is recorded, like every other change

    kind: Mapped[str] = mapped_column(Text)
    file_name: Mapped[str] = mapped_column(Text)
    sheet: Mapped[str | None] = mapped_column(Text)
    header: Mapped[list[str]] = mapped_column(JSONB)
    # What each column of the file is: the key of a column of the kind, or nothing.
    mapping: Mapped[list[str | None]] = mapped_column(JSONB)
    create_missing: Mapped[bool]
    phase: Mapped[str] = mapped_column(Text)
    # Groups of rows that belong together, and how many of them are done in this phase.
    groups: Mapped[int]
    position: Mapped[int]
    attempt: Mapped[uuid.UUID]  # another one with each check
    created_by: Mapped[uuid.UUID]  # a user or an operator
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ImportRow(TenantMixin, Base):
    __tablename__ = "import_row"
    __table_args__ = (
        UniqueConstraint("tenant_id", "job_id", "line"),
        ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["mrp.import_job.tenant_id", "mrp.import_job.id"],
            ondelete="CASCADE",
        ),
        Index("ix_import_row_place", "tenant_id", "job_id", "place"),
        CheckConstraint("status IN ('created', 'changed', 'unchanged', 'refused')", name="status"),
    )
    needs_record = False

    job_id: Mapped[uuid.UUID]
    line: Mapped[int]
    cells: Mapped[list[str]] = mapped_column(JSONB)
    place: Mapped[int]  # of its group
    status: Mapped[str | None] = mapped_column(Text)
    planned: Mapped[str | None] = mapped_column(Text)  # the status after the check
    record_code: Mapped[str | None] = mapped_column(Text)
    record_name: Mapped[str | None] = mapped_column(Text)
    # [{"column", "message_key", "details", "warning"}]
    problems: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
