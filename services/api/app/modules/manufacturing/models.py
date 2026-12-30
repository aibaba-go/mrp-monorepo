"""Manufacturing orders (FR-MFG)."""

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

QUANTITY = Numeric(18, 4)


class ManufacturingOrder(VersionMixin, TenantMixin, Base):
    """One product, made in one go (BR-MFG-001)."""

    __tablename__ = "manufacturing_order"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        # The item keeps its unit as long as somebody has made so many of it.
        ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
        ),
        ForeignKeyConstraint(
            ["tenant_id", "bom_id", "item_id"],
            ["mrp.bom.tenant_id", "mrp.bom.id", "mrp.bom.item_id"],
        ),
        ForeignKeyConstraint(["tenant_id", "lot_id"], ["mrp.lot.tenant_id", "mrp.lot.id"]),
        ForeignKeyConstraint(
            ["tenant_id", "parent_id"],
            ["mrp.manufacturing_order.tenant_id", "mrp.manufacturing_order.id"],
        ),
        ForeignKeyConstraint(
            ["tenant_id", "manager_id"],
            ["mrp.membership.tenant_id", "mrp.membership.id"],
            ondelete="SET NULL (manager_id)",
        ),
        Index("ix_manufacturing_order_item_id", "tenant_id", "item_id"),
        Index("ix_manufacturing_order_bom_id", "tenant_id", "bom_id"),
        Index("ix_manufacturing_order_lot_id", "tenant_id", "lot_id"),
        Index("ix_manufacturing_order_parent_id", "tenant_id", "parent_id"),
        Index("ix_manufacturing_order_manager_id", "tenant_id", "manager_id"),
        Index("ix_manufacturing_order_due_on", "tenant_id", "due_on"),
        CheckConstraint("status IN ('new', 'in_progress', 'done', 'canceled')", name="status"),
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("(bom_id IS NULL) = (bom_revision IS NULL)", name="bom"),
        CheckConstraint(
            "(status = 'done') = (made_quantity IS NOT NULL AND finished_at IS NOT NULL "
            "AND cost IS NOT NULL)",
            name="done",
        ),
    )

    code: Mapped[str] = mapped_column(Text)
    item_id: Mapped[uuid.UUID]  # stays for ever, like the BOM
    unit_id: Mapped[uuid.UUID]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)  # as planned
    bom_id: Mapped[uuid.UUID | None]
    bom_revision: Mapped[int | None]
    lot_id: Mapped[uuid.UUID]  # what is made
    parent_id: Mapped[uuid.UUID | None]  # for which it was made, when both were planned together
    status: Mapped[str] = mapped_column(Text)
    starts_on: Mapped[date | None]
    due_on: Mapped[date]
    manager_id: Mapped[uuid.UUID | None]  # a membership
    notes: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    made_quantity: Mapped[Decimal | None] = mapped_column(QUANTITY)
    cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))  # of all of them, once done

    @property
    def parts_on(self) -> date:
        """When its parts have to be there."""
        return self.starts_on or self.due_on


class ManufacturingPart(TenantMixin, Base):
    """What an order needs; the goods for it are its bookings and what it has used."""

    __tablename__ = "manufacturing_part"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["mrp.manufacturing_order.tenant_id", "mrp.manufacturing_order.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
        ),
        Index("ix_manufacturing_part_order_id", "tenant_id", "order_id"),
        Index("ix_manufacturing_part_item_id", "tenant_id", "item_id"),
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("(per_piece IS NULL) = (conversion IS NULL)", name="per_piece"),
        CheckConstraint("per_piece > 0 AND conversion > 0", name="recipe"),
    )

    order_id: Mapped[uuid.UUID]
    place: Mapped[int]
    item_id: Mapped[uuid.UUID]
    unit_id: Mapped[uuid.UUID]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    # As in the BOM of then; empty when a person has added or changed it.
    per_piece: Mapped[Decimal | None] = mapped_column(QUANTITY)
    conversion: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    # What one of those that were missing at the end was thought to cost.
    owed_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))


class ManufacturingOperation(TenantMixin, Base):
    """As in the routing of then."""

    __tablename__ = "manufacturing_operation"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["mrp.manufacturing_order.tenant_id", "mrp.manufacturing_order.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "work_center_id"], ["mrp.work_center.tenant_id", "mrp.work_center.id"]
        ),
        Index("ix_manufacturing_operation_order_id", "tenant_id", "order_id"),
        Index("ix_manufacturing_operation_work_center_id", "tenant_id", "work_center_id"),
    )

    order_id: Mapped[uuid.UUID]
    place: Mapped[int]
    work_center_id: Mapped[uuid.UUID]
    work_center_name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    waits: Mapped[bool]
    setup_minutes: Mapped[Decimal] = mapped_column(QUANTITY)
    cycle_minutes: Mapped[Decimal] = mapped_column(QUANTITY)
    capacity: Mapped[Decimal] = mapped_column(QUANTITY)
    fixed_cost: Mapped[Decimal] = mapped_column(QUANTITY)
    variable_cost: Mapped[Decimal] = mapped_column(QUANTITY)
    hourly_rate: Mapped[Decimal | None] = mapped_column(QUANTITY)
