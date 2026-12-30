"""Platform operators and the companies they open (FR-ADM)."""

import subprocess
import sys

import pytest

from app.modules.identity import service as identity
from tests.conftest import API_ROOT, process_env
from tests.integration.conftest import OPERATOR_PASSWORD, code_of, token_of

ANN = "ann@example.com"
SIGN_IN_AGAIN = (401, "not_signed_in")


def command(migrated, *args: str, password: str = "") -> subprocess.CompletedProcess[str]:
    env = {
        **process_env(migrated.app),
        "DB_AUTH_USER": migrated.auth.db_user,
        "DB_AUTH_PASSWORD": migrated.auth.db_password.get_secret_value(),
        "APP_HOST": "test",
    }
    return subprocess.run(
        [sys.executable, "-m", "app.cli", "operator", *args],
        cwd=API_ROOT,
        env=env,
        input=password + "\n",
        capture_output=True,
        text=True,
        timeout=60,
    )


async def sign_in(person, username, password=OPERATOR_PASSWORD):
    body = {"username": username, "password": password}
    return await person.post("/admin/auth/sign-in", json=body)


async def test_ac_adm_01_and_ac_adm_02_accounts_by_command(api, migrated):
    refused = command(migrated, "create", "Ops", password="eleven-char")
    assert refused.returncode == 1 and "error.password.length" in refused.stderr
    created = command(migrated, "create", "Ops", password=OPERATOR_PASSWORD)
    assert created.returncode == 0, created.stderr
    assert OPERATOR_PASSWORD not in created.stdout + created.stderr
    assert command(migrated, "create", "OPS", password=OPERATOR_PASSWORD).returncode == 1
    [(stored,)] = await api.sql("SELECT password_hash FROM mrp.operator")
    assert stored.startswith("$argon2id$")

    person = api.browser()
    assert (await sign_in(person, " ops ")).status_code == 204
    assert (await person.get("/admin/me")).json() == {"username": "ops"}

    assert command(migrated, "disable", "ops").returncode == 0
    assert code_of(await person.get("/admin/me")) == SIGN_IN_AGAIN
    assert code_of(await sign_in(person, "ops")) == (401, "invalid_credentials")
    assert command(migrated, "enable", "ops").returncode == 0
    changed = command(migrated, "set-password", "ops", password="new-operator-horse")
    assert changed.returncode == 0
    assert (await sign_in(person, "ops", "new-operator-horse")).status_code == 204
    assert command(migrated, "disable", "nobody").returncode == 1


async def test_wrong_operator_password_is_limited(api):
    await api.operator()
    person = api.browser()
    for _ in range(5):
        assert code_of(await sign_in(person, "ops", "wrong-password")) == (
            401,
            "invalid_credentials",
        )
    assert code_of(await sign_in(person, "ops")) == (429, "too_many_attempts")


async def test_ac_adm_03_two_kinds_of_account(api):
    _, ann = await api.company("A", ANN)
    operator = await api.operator()
    assert code_of(await ann.get("/admin/companies")) == SIGN_IN_AGAIN
    assert code_of(await operator.get("/me")) == SIGN_IN_AGAIN
    # not even when the secret is put into the other cookie
    swapped = [
        ("/admin/companies", "mrp_operator", ann.cookies["mrp_session"]),
        ("/me", "mrp_session", operator.cookies["mrp_operator"]),
    ]
    for path, cookie, secret in swapped:
        person = api.browser()
        person.headers["Cookie"] = f"{cookie}={secret}"
        assert code_of(await person.get(path)) == SIGN_IN_AGAIN


@pytest.mark.parametrize(("minutes", "status"), [(29, 200), (31, 401)])
async def test_ac_adm_04_idle_operator(api, minutes, status):
    operator = await api.operator()
    await api.sql(
        "UPDATE mrp.operator_session SET last_seen_at = now() - make_interval(mins => :m)",
        m=minutes,
    )
    assert (await operator.get("/admin/me")).status_code == status


async def test_ac_adm_05_new_company(api):
    company, ann = await api.company("测试公司", ANN)
    [mine] = (await ann.get("/me")).json()["companies"]
    assert (mine["name"], mine["role"]["is_administrator"]) == ("测试公司", True)
    await api.add(company, ann, "bob@example.com", "sales")
    for name in ("", "x" * 101):
        body = {"name": name, "administrator_email": ANN}
        refused = await (await api.operator()).post("/admin/companies", json=body)
        assert refused.status_code == 422


async def test_ac_adm_06_everything_or_nothing(api, monkeypatch):
    operator = await api.operator()

    async def fails(*args):
        raise RuntimeError

    monkeypatch.setattr(identity, "invite_first_administrator", fails)
    body = {"name": "Half", "administrator_email": ANN}
    assert (await operator.post("/admin/companies", json=body)).status_code == 500
    assert (await operator.get("/admin/companies")).json() == []
    assert (await api.sql("SELECT count(*) FROM mrp.role"))[0][0] == 0


async def test_ac_adm_07_link_of_the_first_administrator_ran_out(api):
    operator = await api.operator()
    body = {"name": "A", "administrator_email": "typo@example.com"}
    company = (await operator.post("/admin/companies", json=body)).json()
    await api.sql("UPDATE mrp.invitation SET expires_at = now() - interval '1 day'")
    path = f"/admin/companies/{company['id']}/invitation"
    renewed = await operator.post(path, json={"email": ANN})
    ann = await api.join(renewed.json()["link"], ANN)
    [mine] = (await ann.get("/me")).json()["companies"]
    assert mine["role"]["is_administrator"] is True
    refused = await operator.post(path, json={"email": "other@example.com"})
    assert code_of(refused) == (409, "administrator_exists")


async def test_ac_adm_08_suspend_and_resume(api):
    company, ann = await api.company("A", ANN)
    operator = await api.operator()
    before = (await ann.inside(company, "GET", "/members")).json()
    path = f"/admin/companies/{company.id}"
    assert (await operator.post(f"{path}/suspend")).status_code == 204
    [listed] = (await operator.get("/admin/companies")).json()
    assert listed["status"] == "suspended"
    assert code_of(await ann.inside(company, "GET", "/members")) == (404, "not_found")
    assert (await ann.get("/me")).json()["companies"] == []
    assert (await operator.post(f"{path}/resume")).status_code == 204
    assert (await ann.inside(company, "GET", "/members")).json() == before


async def test_ac_adm_09_reset_link(api):
    _, ann = await api.company("A", ANN)
    operator = await api.operator()
    link = (await operator.post("/admin/password-reset", json={"email": ANN})).json()["link"]
    body = {"token": token_of(link), "password": "another-horse-8"}
    person = api.browser()
    assert (await person.post("/auth/password-reset/confirm", json=body)).status_code == 204
    assert code_of(await ann.get("/me")) == SIGN_IN_AGAIN
    assert (await person.sign_in(ANN, "another-horse-8")).status_code == 204
    again = await person.post("/auth/password-reset/confirm", json=body)
    assert code_of(again) == (410, "link_invalid")
    unknown = await operator.post("/admin/password-reset", json={"email": "no@example.com"})
    assert code_of(unknown) == (404, "not_found")


async def test_ac_adm_10_not_for_company_administrators(api):
    company, ann = await api.company("A", ANN)
    refused = await ann.inside(company, "POST", "/admin/password-reset", {"email": ANN})
    assert code_of(refused) == SIGN_IN_AGAIN
    paths = api.apps[0].openapi()["paths"]
    creating = [p for p in paths if "reset" in p and not p.startswith("/api/v1/auth/")]
    assert creating == ["/api/v1/admin/password-reset"]


async def test_ac_adm_11_no_access_to_customer_data_yet(api):
    company, _ = await api.company("A", ANN)
    operator = await api.operator()
    for path in ("/members", "/roles", "/invitations"):
        assert code_of(await operator.inside(company, "GET", path)) == SIGN_IN_AGAIN
    listed = await operator.get("/admin/companies")
    about = {"id", "name", "status", "created_at", "administrator_joined", "stock_differs"}
    assert set(listed.json()[0]) == about
    assert ANN not in listed.text
