"""Platform operators inside a customer's company (FR-ADM-08)."""

import asyncio
import json

import pytest

from app.modules.platform import service as platform
from tests.integration.conftest import OPERATOR_PASSWORD, code_of, token_of
from tests.integration.test_action_log import entries, log, new_role

ANN, BOB = "ann@example.com", "bob@example.com"
NOT_FOUND = (404, "not_found")
NOT_SIGNED_IN = (401, "not_signed_in")
INVALID = (410, "visit_link_invalid")


async def ticket(operator, company) -> str:
    created = await operator.post(f"/admin/companies/{company.id}/visit")
    assert created.status_code == 200, created.text
    assert created.json()["link"].startswith("http://test/visit#token=")
    return token_of(created.json()["link"])


async def enter(api, operator, company):
    """The office in a browser of its own, as after pressing "Enter"."""
    office = api.browser()
    started = await office.post("/auth/visit", json={"token": await ticket(operator, company)})
    assert started.json() == {"company_id": company.id}
    return office


async def test_ac_adm_18_enter_change_and_leave(api):
    a, ann = await api.company("A", ANN)
    role = await new_role(ann, a, "Night shift")
    operator = await api.operator("ops1")
    office = await enter(api, operator, a)
    changed = await office.inside(a, "PATCH", f"/roles/{role}", {"name": "Night team"})
    assert changed.status_code == 200
    created = await new_role(office, a, "Day shift")
    assert (await office.post("/auth/sign-out")).status_code == 204
    assert code_of(await office.inside(a, "GET", "/members")) == NOT_SIGNED_IN
    assert (
        await entries(ann, a, actor="operator", since="2026-01-01")
        == [
            ("visit_end", "company", "A"),
            ("create", "role", "Day shift"),
            ("update", "role", "Night team"),
            ("visit", "company", "A"),
        ]
        + (await entries(ann, a, actor="operator"))[4:]
    )
    assert created
    everything = json.dumps(await log(ann, a, page_size=200))
    assert "ops1" not in everything
    who = (
        "SELECT DISTINCT o.username FROM mrp.action_log l JOIN mrp.operator o ON o.id = l.actor_id"
    )
    assert await api.sql(f"{who} WHERE l.action IN ('visit', 'update')") == [("ops1",)]


async def test_ac_adm_19_only_the_entered_company(api):
    a, _ = await api.company("A", ANN)
    b, bob = await api.company("B", BOB)
    role = await new_role(bob, b, "Only in B")
    office = await enter(api, await api.operator(), a)
    assert code_of(await office.inside(b, "GET", "/members")) == NOT_FOUND
    changed = await office.inside(a, "PATCH", f"/roles/{role}", {"name": "Mine"}, If_Match='"1"')
    assert code_of(changed) == NOT_FOUND
    names = [r["name"] for r in (await bob.inside(b, "GET", "/roles")).json()]
    assert "Only in B" in names
    assert [c["name"] for c in (await office.get("/me")).json()["companies"]] == ["A"]


async def test_ac_adm_20_a_ticket_works_once_and_for_60_seconds(api):
    a, ann = await api.company("A", ANN)
    operator = await api.operator()
    used = await ticket(operator, a)
    assert (await api.browser().post("/auth/visit", json={"token": used})).status_code == 200
    assert code_of(await api.browser().post("/auth/visit", json={"token": used})) == INVALID
    late = await ticket(operator, a)
    await api.sql("UPDATE mrp.support_visit SET created_at = now() - interval '61 seconds'")
    assert code_of(await api.browser().post("/auth/visit", json={"token": late})) == INVALID
    # the ticket itself is no session
    fresh = await ticket(operator, a)
    thief = api.browser()
    thief.cookies.set("mrp_session", fresh, domain="test", path="/api")
    assert code_of(await thief.inside(a, "GET", "/members")) == NOT_SIGNED_IN
    assert (await entries(ann, a, action="visit")) == [("visit", "company", "A")]


@pytest.mark.parametrize("end", ["disable", "sign out", "password"])
async def test_ac_adm_21_ends_at_once(api, end):
    a, _ = await api.company("A", ANN)
    operator = await api.operator()
    office = await enter(api, operator, a)
    unused = await ticket(operator, a)
    assert (await office.inside(a, "GET", "/members")).status_code == 200
    if end == "disable":
        await platform.set_operator_active(api.auth, "ops", False)
    elif end == "password":
        await platform.set_operator_password(api.auth, "ops", OPERATOR_PASSWORD + "x")
    else:
        await operator.post("/admin/auth/sign-out")
    assert code_of(await office.inside(a, "GET", "/members")) == NOT_SIGNED_IN
    assert code_of(await api.browser().post("/auth/visit", json={"token": unused})) == INVALID


async def test_a_visit_ends_after_30_minutes(api):
    a, _ = await api.company("A", ANN)
    office = await enter(api, await api.operator(), a)
    await api.sql("UPDATE mrp.support_visit SET last_seen_at = now() - interval '29 minutes'")
    assert (await office.inside(a, "GET", "/members")).status_code == 200
    await api.sql("UPDATE mrp.support_visit SET last_seen_at = now() - interval '31 minutes'")
    assert code_of(await office.inside(a, "GET", "/members")) == NOT_SIGNED_IN


async def test_ac_adm_22_a_suspended_company(api):
    a, ann = await api.company("A", ANN)
    operator = await api.operator()
    await operator.post(f"/admin/companies/{a.id}/suspend")
    office = await enter(api, operator, a)
    assert code_of(await ann.inside(a, "GET", "/members")) == NOT_FOUND
    [member] = (await office.inside(a, "GET", "/members")).json()
    assert member["email"] == ANN


async def test_ac_adm_23_no_account_of_a_customer(api):
    a, _ = await api.company("A", ANN)
    operator = await api.operator()
    office = await enter(api, operator, a)
    me = (await office.get("/me")).json()
    assert (me["visiting"], me["name"], me["email"]) == (True, "ops", "")
    assert me["companies"][0]["role"]["is_administrator"] is True
    passwords = {"current_password": "x", "new_password": "y"}
    assert code_of(await office.patch("/me", json={"name": "X"})) == (403, "forbidden")
    assert code_of(await office.put("/me/password", json=passwords)) == (403, "forbidden")
    assert code_of(await office.get("/admin/companies")) == NOT_SIGNED_IN
    # and the back office alone opens nothing of the company (AC-ADM-11)
    assert code_of(await operator.inside(a, "GET", "/members")) == NOT_SIGNED_IN


async def test_only_operators_get_a_ticket(api):
    a, ann = await api.company("A", ANN)
    assert code_of(await ann.post(f"/admin/companies/{a.id}/visit")) == NOT_SIGNED_IN
    unknown = "/admin/companies/00000000-0000-0000-0000-000000000000/visit"
    assert code_of(await (await api.operator()).post(unknown)) == NOT_FOUND


async def test_the_rules_of_the_company_hold_for_operators(api):
    a, ann = await api.company("A", ANN)
    office = await enter(api, await api.operator(), a)
    member = await api.member_id(a, ann, ANN)
    refused = await office.inside(a, "PATCH", f"/members/{member}", {"status": "inactive"})
    assert code_of(refused) == (409, "last_administrator")
    administrator = f"/roles/{a.roles['administrator']}"
    refused = await office.inside(a, "PATCH", administrator, {"name": "X"})
    assert code_of(refused) == (403, "administrator_role")


async def test_leaving_twice_at_the_same_moment_is_recorded_once(api):
    a, ann = await api.company("A", ANN)
    office = await enter(api, await api.operator(), a)
    await asyncio.gather(*(office.post("/auth/sign-out") for _ in range(4)))
    assert await entries(ann, a, action="visit_end") == [("visit_end", "company", "A")]
    bob = await api.add(a, ann, BOB, "viewer")
    await asyncio.gather(*(bob.post("/auth/sign-out") for _ in range(4)))
    assert await entries(ann, a, action="sign_out") == [("sign_out", "account", "Bob")]
