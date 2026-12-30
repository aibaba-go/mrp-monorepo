"""Imports every ORM module so that Base.metadata is complete (Alembic, tests)."""

import app.core.action_log  # noqa: F401
import app.core.attempts  # noqa: F401
import app.core.checks  # noqa: F401
import app.core.jobs.models  # noqa: F401
import app.core.numbers  # noqa: F401
import app.core.once  # noqa: F401
import app.core.tenant_tables  # noqa: F401
import app.modules.crm.models  # noqa: F401
import app.modules.feedback.models  # noqa: F401
import app.modules.identity.models  # noqa: F401
import app.modules.imports.models  # noqa: F401
import app.modules.inventory.models  # noqa: F401
import app.modules.items.models  # noqa: F401
import app.modules.manufacturing.models  # noqa: F401
import app.modules.platform.models  # noqa: F401
import app.modules.purchasing.models  # noqa: F401
import app.modules.recipes.models  # noqa: F401
import app.modules.settings.models  # noqa: F401
import app.modules.shipping.models  # noqa: F401
