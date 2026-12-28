"""Imports every ORM module so that Base.metadata is complete (Alembic, tests)."""

import app.core.attempts  # noqa: F401
import app.core.jobs.models  # noqa: F401
import app.core.tenant_tables  # noqa: F401
import app.modules.identity.models  # noqa: F401
import app.modules.platform.models  # noqa: F401
