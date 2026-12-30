from datetime import time, timedelta

from app.core.clock import ZONE
from app.core.events import EVENTS
from app.core.jobs.registry import JobRegistry
from app.workers import stock_check


def build_registry() -> JobRegistry:
    """The product's background jobs. Every module's jobs are registered here."""
    registry = JobRegistry()
    EVENTS.register_jobs(registry)
    registry.register(stock_check.KIND, stock_check.run)
    registry.schedule_daily(
        stock_check.KIND, time(2), ZONE, every_company=True, spread=timedelta(minutes=30)
    )
    return registry
