"""Outgoing mail over an encrypted SMTP connection."""

from collections.abc import Awaitable, Callable
from email.message import EmailMessage
from typing import Literal

import aiosmtplib

from app.config import ApiSettings


class EmailNotSent(Exception):
    """The class of the error and the reply code; never the address or the text."""


class Mailer:
    def __init__(
        self,
        host: str,
        port: int,
        sender: str,
        *,
        username: str | None = None,
        password: str | None = None,
        security: Literal["starttls", "ssl", "none"] = "starttls",
        send: Callable[..., Awaitable[object]] = aiosmtplib.send,
    ) -> None:
        self._sender = sender
        self._send = send
        self._options = {
            "hostname": host,
            "port": port,
            "username": username,
            "password": password,
            "use_tls": security == "ssl",
            "start_tls": security == "starttls",
            "timeout": 10,
        }

    async def send(self, to: str, subject: str, body: str) -> None:
        """One try: the person can ask again, and a request must not wait for retries."""
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._sender, to, subject
        message.set_content(body)
        try:
            await self._send(message, **self._options)
        except (aiosmtplib.SMTPException, OSError, ValueError) as exc:
            code = getattr(exc, "code", "")
            raise EmailNotSent(f"{type(exc).__name__} {code}".strip()) from None


def mailer_from(settings: ApiSettings) -> Mailer | None:
    """None when mail is not configured: links are then only shown for copying."""
    if not settings.smtp_host or not settings.smtp_from:
        return None
    password = settings.smtp_password
    return Mailer(
        settings.smtp_host,
        settings.smtp_port,
        settings.smtp_from,
        username=settings.smtp_username,
        password=password.get_secret_value() if password else None,
        security=settings.smtp_security,
    )
