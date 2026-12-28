"""Sign in, sessions, passwords and the own profile (FR-IAM-02, 03, 04, 15)."""

import asyncio
import logging

import pytest

from app.core import credentials
from tests.integration.conftest import PASSWORD, code_of, token_of

BLOCKED = (429, "too_many_attempts")
WRONG = (401, "invalid_credentials")
SIGN_IN_AGAIN = (401, "not_signed_in")
ANN = "ann@example.com"


async def later(api, minutes: int) -> None:
    """As if this much time had passed since the failed attempts."""
    await api.sql(
        "UPDATE mrp.auth_attempt SET failed_at = ARRAY(SELECT t - make_interval(mins => :m) "
        "FROM unnest(failed_at) WITH ORDINALITY AS a(t, n) ORDER BY n)",
        m=minutes,
    )


async def test_ac_iam_15_sign_in_and_out(api):
    await api.company("A", ANN)
    person = api.browser()
    response = await person.sign_in("ANN@example.com")
    assert response.status_code == 204
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert (await person.get("/me")).json()["email"] == ANN
    secret = person.cookies["mrp_session"]
    assert (await person.post("/auth/sign-out")).status_code == 204
    assert "mrp_session" not in person.cookies
    thief = api.browser()
    thief.headers["Cookie"] = f"mrp_session={secret}"
    assert code_of(await thief.get("/me")) == SIGN_IN_AGAIN


async def test_ac_iam_03_five_wrong_passwords(api):
    await api.company("A", ANN)
    browsers = [api.browser(instance=0), api.browser(instance=1)]
    for turn in range(5):
        assert code_of(await browsers[turn % 2].sign_in(ANN, "wrong-password")) == WRONG
    assert code_of(await browsers[0].sign_in(ANN)) == BLOCKED
    await later(api, 14)
    assert code_of(await browsers[1].sign_in(ANN)) == BLOCKED
    await later(api, 1)
    assert (await browsers[1].sign_in(ANN)).status_code == 204


async def test_attempts_at_the_same_moment_do_not_pass_the_limit(api):
    await api.company("A", ANN)
    tries = [api.browser(instance=n % 2).sign_in(ANN, "wrong-password") for n in range(12)]
    answers = [code_of(r) for r in await asyncio.gather(*tries)]
    assert (answers.count(WRONG), answers.count(BLOCKED)) == (5, 7)


async def test_success_forgets_earlier_failures(api):
    await api.company("A", ANN)
    person = api.browser()
    for _ in range(2):
        for _ in range(4):
            assert code_of(await person.sign_in(ANN, "wrong-password")) == WRONG
        assert (await person.sign_in(ANN)).status_code == 204


async def test_ac_iam_16_many_failures_from_one_address(api):
    await api.company("A", ANN)
    attacker = api.browser(ip="10.0.0.66")
    for number in range(30):
        response = await attacker.sign_in(f"nobody{number}@example.com", "wrong-password")
        assert code_of(response) == WRONG
    assert code_of(await attacker.sign_in(ANN)) == BLOCKED
    assert (await api.browser(ip="10.0.0.7").sign_in(ANN)).status_code == 204


async def test_ac_iam_04_unknown_email(api, monkeypatch):
    await api.company("A", ANN)
    calculations = []

    class Counting:
        def verify(self, password_hash, password):
            calculations.append(password)
            return original.verify(password_hash, password)

    original = credentials._hasher
    monkeypatch.setattr(credentials, "_hasher", Counting())
    answers = []
    for email in ("nobody@example.com", ANN):
        response = await api.browser().sign_in(email, "wrong-password")
        answers.append({**response.json(), "request_id": "", "status": response.status_code})
    assert answers[0] == answers[1]
    assert calculations == ["wrong-password"] * 2


async def test_ac_iam_17_unsuitable_passwords(api, caplog):
    operator = await api.operator()
    body = {"name": "Company 1", "administrator_email": "a@longer.example"}
    created = (await operator.post("/admin/companies", json=body)).json()
    token = token_of(created["invitation"]["link"])
    person = api.browser()

    async def choose(password):
        body = {"token": token, "name": "Ann", "password": password}
        return await person.post("/auth/invitation/accept", json=body)

    with caplog.at_level(logging.DEBUG):
        for password, reason in (
            ("nine-char", "length"),
            ("1234567890", "common"),
            ("A@longer.example", "same_as_name"),
        ):
            refused = await choose(password)
            assert code_of(refused) == (422, "weak_password")
            assert refused.json()["message_key"] == f"error.password.{reason}"
        assert (await choose("ten-chars!")).status_code == 200
    [(stored,)] = await api.sql("SELECT password_hash FROM mrp.app_user")
    assert stored.startswith("$argon2id$v=19$m=65536,t=3,p=1$")
    assert "ten-chars!" not in caplog.text + stored


@pytest.mark.parametrize(
    ("column", "age", "valid"),
    [
        ("last_seen_at", "7 hours 59 minutes", True),  # AC-IAM-18
        ("last_seen_at", "8 hours 1 minute", False),  # AC-IAM-18
        ("created_at", "11 hours 59 minutes", True),  # AC-IAM-19
        ("created_at", "12 hours 1 minute", False),  # AC-IAM-19
    ],
)
async def test_ac_iam_18_and_ac_iam_19_end_of_a_session(api, column, age, valid):
    _, ann = await api.company("A", ANN)
    move = f"UPDATE mrp.user_session SET {column} = now() - CAST(:age AS text)::interval"
    await api.sql(move, age=age)
    response = await ann.get("/me")
    if not valid:
        assert code_of(response) == SIGN_IN_AGAIN
        return
    assert response.status_code == 200
    [(fresh,)] = await api.sql(
        "SELECT last_seen_at > now() - interval '1 minute' FROM mrp.user_session"
    )
    assert fresh  # the idle time starts again


async def test_ac_iam_20_request_from_another_website(api):
    _, ann = await api.company("A", ANN)
    foreign = api.browser(marked=False)
    foreign.cookies = ann.cookies
    assert (await foreign.get("/me")).status_code == 200
    refused = await foreign.patch("/me", json={"name": "Changed"})
    assert code_of(refused) == (403, "cross_site")
    assert (await ann.get("/me")).json()["name"] == "Ann"


async def test_ac_iam_11_new_password_ends_other_sessions(api):
    _, here = await api.company("A", ANN)
    there = api.browser()
    await there.sign_in(ANN)
    body = {"current_password": PASSWORD, "new_password": "another-horse-8"}
    assert (await here.put("/me/password", json=body)).status_code == 204
    assert (await here.get("/me")).status_code == 200
    assert code_of(await there.get("/me")) == SIGN_IN_AGAIN
    assert code_of(await there.sign_in(ANN)) == WRONG
    assert (await there.sign_in(ANN, "another-horse-8")).status_code == 204


async def test_ac_iam_21_wrong_current_password(api):
    _, ann = await api.company("A", ANN)
    body = {"current_password": "wrong-password", "new_password": "another-horse-8"}
    for _ in range(5):
        assert code_of(await ann.put("/me/password", json=body)) == (422, "wrong_password")
    assert code_of(await api.browser().sign_in(ANN)) == BLOCKED
    await later(api, 15)
    assert (await api.browser().sign_in(ANN)).status_code == 204


async def request_reset(person, email):
    return await person.post("/auth/password-reset/request", json={"email": email})


async def set_password(person, token, password):
    body = {"token": token, "password": password}
    return await person.post("/auth/password-reset/confirm", json=body)


async def test_ac_iam_22_reset_by_mail(api, mailer):
    _, ann = await api.company("A", ANN)
    mailer.sent.clear()
    person = api.browser()
    answers = [await request_reset(person, email) for email in (ANN, "nobody@example.com")]
    assert [(r.status_code, r.content) for r in answers] == [(204, b"")] * 2
    [(to, body)] = mailer.sent
    assert to == ANN
    token = token_of(body)
    # a refused password does not use the link up
    assert code_of(await set_password(person, token, "short")) == (422, "weak_password")
    assert (await set_password(person, token, "another-horse-8")).status_code == 204
    assert code_of(await ann.get("/me")) == SIGN_IN_AGAIN
    assert code_of(await set_password(person, token, "third-horse-9")) == (410, "link_invalid")
    assert (await person.sign_in(ANN, "another-horse-8")).status_code == 204


async def test_at_most_three_reset_mails(api, mailer):
    """BR-IAM-007: nobody can fill a mailbox through this system."""
    await api.company("A", ANN)
    mailer.sent.clear()
    for _ in range(5):
        assert (await request_reset(api.browser(), ANN)).status_code == 204
    assert len(mailer.sent) == 3
    await later(api, 15)
    await request_reset(api.browser(), ANN)
    assert len(mailer.sent) == 4


async def test_reset_mail_that_fails_is_only_logged(api, mailer, caplog):
    await api.company("A", ANN)
    mailer.broken = True
    assert (await request_reset(api.browser(), ANN)).status_code == 204
    assert "password reset mail not sent: SMTPConnectError" in caplog.text
    assert ANN not in caplog.text


async def test_ac_iam_23_expired_reset_link(api, mailer):
    await api.company("A", ANN)
    mailer.sent.clear()
    await request_reset(api.browser(), ANN)
    await api.sql("UPDATE mrp.password_reset SET expires_at = expires_at - interval '61 minutes'")
    token = token_of(mailer.sent[0][1])
    refused = await set_password(api.browser(), token, "another-horse-8")
    assert code_of(refused) == (410, "link_invalid")
    assert (await api.browser().sign_in(ANN)).status_code == 204


async def test_ac_iam_24_no_mail_service(api):
    await api.company("A", ANN)
    for email in (ANN, "nobody@example.com"):
        assert code_of(await request_reset(api.browser(), email)) == (503, "email_unavailable")


async def test_ac_iam_42_own_name_and_language(api):
    _, ann = await api.company("A", ANN)
    assert (await ann.patch("/me", json={"name": "สมชาย", "locale": "th"})).status_code == 204
    again = api.browser()
    await again.sign_in(ANN)
    for name in ("", "   ", "x" * 101, "a\x00b"):
        assert (await again.patch("/me", json={"name": name})).status_code == 422
    me = (await again.get("/me")).json()
    assert (me["name"], me["locale"]) == ("สมชาย", "th")
