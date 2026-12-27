"""Runtime configuration, read only from environment variables (FR-PLAT-03).

Credentials have no defaults. A missing value stops startup with an error that names the
variables and never echoes any provided value.
"""

from pydantic import SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigError(RuntimeError):
    """Required configuration is missing or invalid."""


class Settings(BaseSettings):
    # An empty variable counts as missing: Compose passes unset values as "".
    model_config = SettingsConfigDict(case_sensitive=False, extra="ignore", env_ignore_empty=True)

    db_host: str
    db_port: int = 5432
    db_name: str
    db_user: str
    db_password: SecretStr
    app_version: str = "dev"


def load_settings() -> Settings:
    try:
        return Settings()  # pyright: ignore[reportCallIssue]  # values come from the environment
    except ValidationError as exc:
        order = list(Settings.model_fields)
        missing = {str(err["loc"][0]) for err in exc.errors() if err["type"] == "missing"}
        invalid = {str(err["loc"][0]) for err in exc.errors()} - missing
        parts: list[str] = []
        for label, names in (("missing", missing), ("invalid", invalid)):
            if names:
                listed = ", ".join(n.upper() for n in order if n in names)
                parts.append(f"{label} configuration: {listed}")
        raise ConfigError("; ".join(parts)) from None
