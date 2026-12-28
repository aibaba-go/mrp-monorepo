"""Rules without a database: attempts, links, cookies and mail (BR-IAM)."""

import asyncio
from datetime import UTC, datetime, timedelta
from email import message_from_bytes, policy

import pytest

from app.core.attempts import is_blocked
from app.integrations.email import EmailNotSent, Mailer, mailer_from

NOW = datetime(2027, 1, 10, 9, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("minutes_ago", "blocked"),
    [
        ([4, 3, 2, 1], False),
        ([5, 4, 3, 2, 1], True),
        ([29, 25, 20, 18, 14], True),  # all within 15 minutes, the last one 14 minutes ago
        ([30, 25, 20, 18, 15], False),  # 15 minutes after the last failure
        ([16, 4, 3, 2, 0], False),  # the first and the last are 16 minutes apart
    ],
)
def test_br_iam_002_five_failures_in_fifteen_minutes(minutes_ago, blocked):
    failures = [NOW - timedelta(minutes=m) for m in minutes_ago]
    assert is_blocked(failures, 5, NOW) is blocked


@pytest.mark.parametrize(
    ("app_host", "link", "secure"),
    [
        ("mrp.example", "https://mrp.example/invitation#token=abc", True),
        ("http://mrp.localhost:8090", "http://mrp.localhost:8090/invitation#token=abc", False),
    ],
)
def test_links_and_cookies_follow_the_host(settings, app_host, link, secure):
    settings = settings.model_copy(update={"app_host": app_host})
    assert settings.link("invitation", "abc") == link
    assert settings.secure_cookies is secure


async def test_mail_over_a_real_connection():
    """Against a small SMTP server on this computer; real delivery needs an SMTP account."""
    received = {}

    async def serve(reader, writer):
        def say(line):
            writer.write(line.encode() + b"\r\n")

        say("220 test")
        while line := await reader.readline():
            word = line.split()[0].upper()
            if word == b"DATA":
                say("354 go on")
                received["message"] = await reader.readuntil(b"\r\n.\r\n")
                say("250 ok")
            elif word == b"QUIT":
                say("221 bye")
                break
            elif word == b"RCPT" and b"refused" in line:
                say("550 no such user")
            else:
                if word == b"RCPT":
                    received["to"] = line
                say("250 ok")
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    mailer = Mailer("127.0.0.1", port, "mrp@example.com", security="none")
    await mailer.send("ann@example.com", "คำเชิญ", "เปิดลิงก์นี้ https://x/#token=1")
    with pytest.raises(EmailNotSent) as error:
        await mailer.send("refused@example.com", "s", "b")
    server.close()
    message = message_from_bytes(received["message"], policy=policy.default)
    assert message["Subject"] == "คำเชิญ"
    assert "เปิดลิงก์นี้ https://x/#token=1" in message.get_content()
    assert b"ann@example.com" in received["to"]
    assert "refused@example.com" not in str(error.value)


def test_mail_is_optional(settings):
    assert mailer_from(settings) is None
    configured = settings.model_copy(update={"smtp_host": "smtp.example", "smtp_from": "a@b.c"})
    assert mailer_from(configured) is not None
