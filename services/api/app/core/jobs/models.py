import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.tenant_tables import CURRENT_TENANT, Tenant


class Job(Base):
    __tablename__ = "job"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'done', 'failed')", name="status"),
        CheckConstraint("(status = 'running') = (lease_token IS NOT NULL)", name="lease_token"),
        CheckConstraint("(status = 'running') = (lease_until IS NOT NULL)", name="lease_until"),
        CheckConstraint("max_retries >= 0", name="max_retries"),
        # platform jobs have no company; their keys are unique among themselves
        Index(
            "uq_job_tenant_id_dedupe_key",
            "tenant_id",
            "dedupe_key",
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where=text("dedupe_key IS NOT NULL"),
        ),
        Index("ix_job_queued", "run_at", "id", postgresql_where=text("status = 'queued'")),
        Index("ix_job_running", "lease_until", postgresql_where=text("status = 'running'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=func.uuidv7())
    # The company the job runs in; NULL = a job of the platform (FR-PLAT-16).
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(Tenant.id), server_default=CURRENT_TENANT
    )
    kind: Mapped[str] = mapped_column(Text)
    # Arguments only: IDs, never names, prices or other personal data.
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    status: Mapped[str] = mapped_column(Text, server_default="queued")
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    attempts: Mapped[int] = mapped_column(server_default="0")
    max_retries: Mapped[int] = mapped_column(server_default="3")
    lease_token: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dedupe_key: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
