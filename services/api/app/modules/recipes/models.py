"""How products are made: work centers, routings, BOMs and their versions (FR-MFD)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.tenant_tables import TenantMixin
from app.core.versions import VersionMixin

QUANTITY = Numeric(18, 4)


class WorkCenter(VersionMixin, TenantMixin, Base):
    """Machines or places that do the same work; "wait" is time without one, like drying."""

    __tablename__ = "work_center"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        UniqueConstraint("tenant_id", "id", "kind"),  # operations hold on to the kind
        CheckConstraint("kind IN ('work', 'wait')", name="kind"),
        CheckConstraint("hourly_rate >= 0", name="hourly_rate"),
        CheckConstraint("kind = 'work' OR hourly_rate IS NULL", name="wait"),
    )

    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    # in the currency of the company; empty: the costs of the operation count
    hourly_rate: Mapped[Decimal | None] = mapped_column(QUANTITY)


class RecipeMixin(VersionMixin, TenantMixin):
    """What routings and BOMs have in common."""

    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)  # empty: that of the product
    item_id: Mapped[uuid.UUID]  # the product; stays for ever
    notes: Mapped[str | None] = mapped_column(Text)
    # The number of the newest `RecipeVersion`; `version` also counts other changes.
    revision: Mapped[int]
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Routing(RecipeMixin, Base):
    __tablename__ = "routing"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        UniqueConstraint("tenant_id", "id", "item_id"),
        ForeignKeyConstraint(["tenant_id", "item_id"], ["mrp.item.tenant_id", "mrp.item.id"]),
        Index("ix_routing_item_id", "tenant_id", "item_id"),
    )


class Operation(TenantMixin, Base):
    __tablename__ = "operation"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "routing_id"],
            ["mrp.routing.tenant_id", "mrp.routing.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "work_center_id", "kind"],
            ["mrp.work_center.tenant_id", "mrp.work_center.id", "mrp.work_center.kind"],
        ),
        Index("ix_operation_routing_id", "tenant_id", "routing_id"),
        Index("ix_operation_work_center_id", "tenant_id", "work_center_id"),
        CheckConstraint("setup_minutes >= 0 AND cycle_minutes >= 0", name="minutes"),
        CheckConstraint("capacity > 0", name="capacity"),
        CheckConstraint("fixed_cost >= 0 AND variable_cost >= 0", name="costs"),
        CheckConstraint(
            "kind = 'work' OR "
            "(setup_minutes = 0 AND capacity = 1 AND fixed_cost = 0 AND variable_cost = 0)",
            name="wait",
        ),
    )

    routing_id: Mapped[uuid.UUID]
    place: Mapped[int]
    work_center_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    setup_minutes: Mapped[Decimal] = mapped_column(QUANTITY)
    cycle_minutes: Mapped[Decimal] = mapped_column(QUANTITY)
    capacity: Mapped[Decimal] = mapped_column(QUANTITY)  # pieces in one cycle
    fixed_cost: Mapped[Decimal] = mapped_column(QUANTITY)
    variable_cost: Mapped[Decimal] = mapped_column(QUANTITY)  # of each cycle


class Bom(RecipeMixin, Base):
    __tablename__ = "bom"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        UniqueConstraint("tenant_id", "id", "item_id"),
        ForeignKeyConstraint(["tenant_id", "item_id"], ["mrp.item.tenant_id", "mrp.item.id"]),
        Index("ix_bom_item_id", "tenant_id", "item_id"),
    )


class BomLine(TenantMixin, Base):
    """The foreign keys hold the unit of the item and the conversion while the line exists, as a
    purchase term does."""

    __tablename__ = "bom_line"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "bom_id"], ["mrp.bom.tenant_id", "mrp.bom.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
        ),
        ForeignKeyConstraint(
            ["tenant_id", "unit_id", "sub_unit"],
            [
                "mrp.unit_conversion.tenant_id",
                "mrp.unit_conversion.unit_id",
                "mrp.unit_conversion.name",
            ],
        ),
        Index("ix_bom_line_bom_id", "tenant_id", "bom_id"),
        Index("ix_bom_line_item_id", "tenant_id", "item_id"),
        CheckConstraint("quantity > 0", name="quantity"),
    )

    bom_id: Mapped[uuid.UUID]
    place: Mapped[int]
    item_id: Mapped[uuid.UUID]
    unit_id: Mapped[uuid.UUID]
    sub_unit: Mapped[str | None] = mapped_column(Text)  # empty: the unit of the item
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)  # for one piece of the product
    notes: Mapped[str | None] = mapped_column(Text)


class BomRouting(TenantMixin, Base):
    """A routing that a BOM can use. Both keys contain the product, so it is the same one."""

    __tablename__ = "bom_routing"
    __table_args__ = (
        UniqueConstraint("tenant_id", "bom_id", "routing_id"),
        ForeignKeyConstraint(
            ["tenant_id", "bom_id", "item_id"],
            ["mrp.bom.tenant_id", "mrp.bom.id", "mrp.bom.item_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "routing_id", "item_id"],
            ["mrp.routing.tenant_id", "mrp.routing.id", "mrp.routing.item_id"],
        ),
        Index("ix_bom_routing_routing_id", "tenant_id", "routing_id"),
    )

    bom_id: Mapped[uuid.UUID]
    routing_id: Mapped[uuid.UUID]
    item_id: Mapped[uuid.UUID]


class RecipeVersion(TenantMixin, Base):
    """The content of a BOM or routing after one change. Rows are only added: the database
    account has no right to change or delete them."""

    __tablename__ = "recipe_version"
    __table_args__ = (
        UniqueConstraint("tenant_id", "bom_id", "number"),
        UniqueConstraint("tenant_id", "routing_id", "number"),
        ForeignKeyConstraint(["tenant_id", "bom_id"], ["mrp.bom.tenant_id", "mrp.bom.id"]),
        ForeignKeyConstraint(
            ["tenant_id", "routing_id"], ["mrp.routing.tenant_id", "mrp.routing.id"]
        ),
        CheckConstraint("num_nonnulls(bom_id, routing_id) = 1", name="one"),
    )

    bom_id: Mapped[uuid.UUID | None]
    routing_id: Mapped[uuid.UUID | None]
    number: Mapped[int]
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # as in the action log
    actor_kind: Mapped[str] = mapped_column(Text)
    actor_name: Mapped[str | None] = mapped_column(Text)
