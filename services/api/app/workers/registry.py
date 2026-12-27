from app.core.jobs.registry import JobRegistry


def build_registry() -> JobRegistry:
    """The product's background jobs. Every module's jobs are registered here."""
    return JobRegistry()
