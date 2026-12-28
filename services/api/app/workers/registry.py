from app.core.events import EVENTS
from app.core.jobs.registry import JobRegistry


def build_registry() -> JobRegistry:
    """The product's background jobs. Every module's jobs are registered here."""
    registry = JobRegistry()
    EVENTS.register_jobs(registry)
    return registry
