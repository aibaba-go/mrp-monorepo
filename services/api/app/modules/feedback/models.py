"""What customers say after they have got their goods (FR-FBK)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.tenant_tables import TenantMixin
from app.core.versions import VersionMixin


def _of(column: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"mrp.{table}.tenant_id", f"mrp.{table}.id"]
    )


class Feedback(VersionMixin, TenantMixin, Base):
    __tablename__ = "feedback"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        _of("order_id", "customer_order"),
        _of("shipment_id", "shipment"),
        _of("shipment_line_id", "shipment_line"),
        _of("replacement_id", "customer_order"),
        _of("manufacturing_order_id", "manufacturing_order"),
        _of("bom_id", "bom"),
        ForeignKeyConstraint(
            ["tenant_id", "manager_id"],
            ["mrp.membership.tenant_id", "mrp.membership.id"],
            ondelete="SET NULL (manager_id)",
        ),
        Index("ix_feedback_order_id", "tenant_id", "order_id"),
        Index("ix_feedback_shipment_id", "tenant_id", "shipment_id"),
        Index("ix_feedback_shipment_line_id", "tenant_id", "shipment_line_id"),
        Index("ix_feedback_replacement_id", "tenant_id", "replacement_id"),
        Index("ix_feedback_manufacturing_order_id", "tenant_id", "manufacturing_order_id"),
        Index("ix_feedback_bom_id", "tenant_id", "bom_id"),
        Index("ix_feedback_manager_id", "tenant_id", "manager_id"),
        CheckConstraint(
            "kind IN ('quality', 'quantity', 'delivery', 'packaging', 'other')", name="kind"
        ),
        CheckConstraint("status IN ('open', 'in_progress', 'done')", name="status"),
        CheckConstraint(
            "solution IN ('nothing', 'replacement', 'rework', 'bom_change')", name="solution"
        ),
        CheckConstraint(
            "(status = 'done') = (done_at IS NOT NULL) AND "
            "(status <> 'done' OR (solution IS NOT NULL AND result IS NOT NULL))",
            name="done",
        ),
        CheckConstraint("shipment_line_id IS NULL OR shipment_id IS NOT NULL", name="line"),
        CheckConstraint(
            "quantity IS NULL OR (quantity > 0 AND shipment_line_id IS NOT NULL)", name="quantity"
        ),
    )

    code: Mapped[str] = mapped_column(Text)
    order_id: Mapped[uuid.UUID]  # stays for ever
    shipment_id: Mapped[uuid.UUID | None]
    shipment_line_id: Mapped[uuid.UUID | None]  # which goods, of which lot
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))  # so many of them
    kind: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    reported_on: Mapped[date]
    manager_id: Mapped[uuid.UUID | None]  # a membership: who takes care of it
    status: Mapped[str] = mapped_column(Text)
    solution: Mapped[str | None] = mapped_column(Text)
    result: Mapped[str | None] = mapped_column(Text)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What was done about it.
    replacement_id: Mapped[uuid.UUID | None]  # a customer order
    manufacturing_order_id: Mapped[uuid.UUID | None]
    bom_id: Mapped[uuid.UUID | None]
