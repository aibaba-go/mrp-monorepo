"""Runtime configuration, read only from environment variables (FR-PLAT-03).

Credentials have no defaults. A missing value stops startup with an error that names the
variables and never echoes any provided value.
"""

from typing import Literal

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


class WorkerSettings(Settings):
    """The worker also claims jobs of every company, with an account of its own (FR-PLAT-16)."""

    db_dispatcher_user: str = "mrp_dispatcher"
    db_dispatcher_password: SecretStr

    def for_dispatcher(self) -> Settings:
        return self.model_copy(
            update={"db_user": self.db_dispatcher_user, "db_password": self.db_dispatcher_password}
        )


class ApiSettings(Settings):
    """The API also uses the account for sign-in data (identity-and-members plan, U1)."""

    db_auth_user: str = "mrp_auth"
    db_auth_password: SecretStr
    # Where customers open the system; links in messages start with it. Like Caddy's own
    # setting: a host name means HTTPS, only a local environment writes http:// in front.
    app_host: str
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None
    smtp_security: Literal["starttls", "ssl"] = "starttls"

    def for_auth(self) -> Settings:
        return self.model_copy(
            update={"db_user": self.db_auth_user, "db_password": self.db_auth_password}
        )

    @property
    def app_url(self) -> str:
        return self.app_host if "://" in self.app_host else f"https://{self.app_host}"

    @property
    def secure_cookies(self) -> bool:
        return self.app_url.startswith("https://")

    def link(self, page: str, token: str) -> str:
        """The token stands behind `#`, which a browser never sends to a server."""
        return f"{self.app_url}/{page}#token={token}"


def load_settings() -> Settings:
    return _load(Settings)


def load_api_settings() -> ApiSettings:
    return _load(ApiSettings)


def load_worker_settings() -> WorkerSettings:
    return _load(WorkerSettings)


def _load[T: Settings](cls: type[T]) -> T:
    try:
        return cls()  # pyright: ignore[reportCallIssue]  # values come from the environment
    except ValidationError as exc:
        order = list(cls.model_fields)
        missing = {str(err["loc"][0]) for err in exc.errors() if err["type"] == "missing"}
        invalid = {str(err["loc"][0]) for err in exc.errors()} - missing
        parts: list[str] = []
        for label, names in (("missing", missing), ("invalid", invalid)):
            if names:
                listed = ", ".join(n.upper() for n in order if n in names)
                parts.append(f"{label} configuration: {listed}")
        raise ConfigError("; ".join(parts)) from None
