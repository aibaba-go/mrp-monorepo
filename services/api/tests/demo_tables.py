"""Two sample business tables, written like real ones. The product has none yet, and the rules
of the isolation must not depend on one module."""

import uuid

from sqlalchemy import ForeignKeyConstraint, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.tenant_tables import TenantMixin


class DemoItem(TenantMixin, Base):
    __tablename__ = "demo_item"
    needs_record = False
    __table_args__ = (UniqueConstraint("tenant_id", "number"),)

    number: Mapped[str] = mapped_column(Text)


class DemoLine(TenantMixin, Base):
    __tablename__ = "demo_line"
    needs_record = False
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "item_id"], ["mrp.demo_item.tenant_id", "mrp.demo_item.id"]
        ),
    )

    item_id: Mapped[uuid.UUID]
