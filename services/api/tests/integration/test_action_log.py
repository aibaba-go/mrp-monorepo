"""The action log: writing (FR-IAM-14) and reading (FR-IAM-22)."""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import delete, text
from sqlalchemy.exc import ProgrammingError

from app.core.db import create_engine
from app.core.tenancy import company_scope
from app.modules.identity.models import Role
from tests.integration.conftest import PASSWORD, code_of, token_of

ANN, BOB, EVE = "ann@example.com", "bob@example.com", "eve@example.com"


async def log(person, company, **wanted) -> dict:
    query = "&".join(f"{name}={value}" for name, value in wanted.items())
    response = await person.inside(company, "GET", f"/action-log?{query}")
    assert response.status_code == 200, response.text
    return response.json()


async def entries(person, company, **wanted) -> list[tuple[str, str, str]]:
    """(action, kind, name), newest first."""
    found = await log(person, company, **wanted)
    return [(e["action"], e["record_kind"], e["record_name"]) for e in found["items"]]


async def new_role(person, company, name, permissions=()) -> str:
    body = {"name": name, "permissions": list(permissions)}
    response = await person.inside(company, "POST", "/roles", body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def test_ac_iam_60_change_of_a_role(api):
    a, ann = await api.company("A", ANN)
    role = await new_role(ann, a, "Night shift", ["members:read"])
    body = {"name": "Night team", "permissions": ["members:read", "members:update"]}
    before = datetime.now(ZoneInfo("UTC"))
    await ann.inside(a, "PATCH", f"/roles/{role}", body)
    newest = (await log(ann, a))["items"][0]
    assert abs(datetime.fromisoformat(newest.pop("at")) - before) < timedelta(seconds=30)
    newest.pop("id")
    assert newest == {
        "actor_kind": "member",
        "actor_name": "Ann",
        "action": "update",
        "record_kind": "role",
        "record_id": role,
        "record_name": "Night team",
        "changes": {
            "name": ["Night shift", "Night team"],
            "permissions": [["members:read"], ["members:read", "members:update"]],
        },
        "ip": "10.0.0.1",
    }


async def test_ac_iam_61_a_refused_change_leaves_no_entry(api):
    a, ann = await api.company("A", ANN)
    before = (await log(ann, a))["total"]
    path = f"/members/{await api.member_id(a, ann, ANN)}"
    refused = await ann.inside(a, "PATCH", path, {"status": "inactive"})
    assert code_of(refused) == (409, "last_administrator")
    assert (await log(ann, a))["total"] == before


async def test_a_change_of_nothing_leaves_no_entry(api):
    a, ann = await api.company("A", ANN)
    role = await new_role(ann, a, "Night shift")
    before = (await log(ann, a))["total"]
    assert (await ann.inside(a, "PATCH", f"/roles/{role}", {"name": "Night shift"})).is_success
    assert (await log(ann, a))["total"] == before


async def test_ac_iam_62_without_the_entry_nothing_is_saved(api):
    a, ann = await api.company("A", ANN)
    await api.sql("REVOKE INSERT ON mrp.action_log FROM mrp_app")
    try:
        body = {"name": "Night shift", "permissions": []}
        assert code_of(await ann.inside(a, "POST", "/roles", body)) == (500, "internal_error")
    finally:
        await api.sql("GRANT INSERT ON mrp.action_log TO mrp_app")
    roles = (await ann.inside(a, "GET", "/roles")).json()
    assert "Night shift" not in [r["name"] for r in roles]


async def test_a_forgotten_entry_is_found(db, companies):
    with company_scope(companies.a), pytest.raises(RuntimeError, match="role was changed without"):
        async with db.begin() as session:
            session.add(Role(name="Secretly", permissions=[]))
    with company_scope(companies.a):
        async with db.begin() as session:
            assert (await session.execute(text("SELECT count(*) FROM mrp.role"))).scalar_one() == 0


@pytest.mark.parametrize("account", ["app", "auth"])
@pytest.mark.parametrize(
    "change", ["UPDATE mrp.action_log SET ip = ''", "DELETE FROM mrp.action_log"]
)
async def test_ac_iam_63_entries_cannot_be_changed(api, migrated, account, change):
    a, _ = await api.company("A", ANN)
    engine = create_engine(getattr(migrated, account))
    async with engine.connect() as conn:
        await conn.execute(text("SELECT set_config('app.tenant_id', :id, true)"), {"id": a.id})
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.execute(text(change))
    await engine.dispose()


async def test_ac_iam_64_no_secrets(api):
    a, ann = await api.company("A", ANN)
    bob = await api.add(a, ann, BOB, "sales")
    new = "another-horse-8"
    body = {"current_password": PASSWORD, "new_password": new}
    assert (await bob.put("/me/password", json=body)).status_code == 204
    invite = {"email": EVE, "role_id": a.roles["sales"]}
    invited = (await ann.inside(a, "POST", "/invitations", invite)).json()["link"]
    operator = await api.operator()
    reset = (await operator.post("/admin/password-reset", json={"email": BOB})).json()["link"]
    assert (await entries(ann, a))[:3] == [
        ("password_link", "account", "Bob"),
        ("create", "invitation", EVE),
        ("password", "account", "Bob"),
    ]
    everything = json.dumps(await log(ann, a, page_size=200))
    rows = await api.sql("SELECT row_to_json(l)::text FROM mrp.action_log l")
    for secret in (PASSWORD, new, token_of(invited), token_of(reset)):
        assert secret not in everything
        assert not any(secret in row[0] for row in rows)


async def test_ac_iam_65_signing_in_and_out(api):
    a, ann = await api.company("A", ANN)
    b, _ = await api.company("B", BOB)
    c, cid = await api.company("C", "cid@example.com")
    await api.add(a, ann, BOB, "viewer")
    await api.add(c, cid, BOB, "viewer")
    member = await api.member_id(c, cid, BOB)
    await cid.inside(c, "PATCH", f"/members/{member}", {"status": "inactive"})
    count = "SELECT count(*) FROM mrp.action_log WHERE tenant_id = :t AND action = :a"

    async def counts(action):
        return [(await api.sql(count, t=t.id, a=action))[0][0] for t in (a, b, c)]

    before = await counts("sign_in")
    bob = api.browser()
    assert (await bob.sign_in(BOB, "wrong")).status_code == 401
    assert await counts("sign_in") == before
    await bob.sign_in(BOB)
    assert await counts("sign_in") == [before[0] + 1, before[1] + 1, before[2]]
    await bob.post("/auth/sign-out")
    assert await counts("sign_out") == [1, 1, 0]
    await bob.post("/auth/sign-out")  # nobody is signed in any more
    assert await counts("sign_out") == [1, 1, 0]


async def test_ac_iam_66_operators(api):
    a, ann = await api.company("A", ANN)
    operator = await api.operator("ops1")
    for step in ("suspend", "suspend", "resume"):  # the second one changes nothing
        assert (await operator.post(f"/admin/companies/{a.id}/{step}")).status_code == 204
    found = await log(ann, a, actor="operator", kind="company", action="status")
    assert [(e["actor_kind"], e["actor_name"], e["changes"]) for e in found["items"]] == [
        ("operator", None, {"status": ["suspended", "active"]}),
        ("operator", None, {"status": ["active", "suspended"]}),
    ]
    assert "ops1" not in json.dumps(await log(ann, a, page_size=200))


async def test_every_action_on_members_and_invitations(api):
    a, ann = await api.company("A", ANN)
    invite = {"email": EVE, "role_id": a.roles["sales"]}
    await ann.inside(a, "POST", "/invitations", invite)
    [invitation] = (await ann.inside(a, "GET", "/invitations")).json()
    await ann.inside(a, "POST", f"/invitations/{invitation['id']}/renew")
    await ann.inside(a, "DELETE", f"/invitations/{invitation['id']}")
    await api.add(a, ann, BOB, "sales")
    path = f"/members/{await api.member_id(a, ann, BOB)}"
    await ann.inside(a, "PATCH", path, {"role_id": a.roles["viewer"]})
    await ann.inside(a, "PATCH", path, {"status": "inactive"})
    await ann.inside(a, "DELETE", path)
    role = await new_role(ann, a, "Night shift")
    await ann.inside(a, "DELETE", f"/roles/{role}")
    await ann.patch("/me", json={"name": "Anna", "locale": "en"})
    assert (await entries(ann, a))[:11] == [
        ("update", "account", "Anna"),
        ("delete", "role", "Night shift"),
        ("create", "role", "Night shift"),
        ("delete", "member", "Bob"),
        ("status", "member", "Bob"),
        ("update", "member", "Bob"),
        ("create", "member", "Bob"),
        ("create", "invitation", BOB),
        ("delete", "invitation", EVE),
        ("update", "invitation", EVE),
        ("create", "invitation", EVE),
    ]
    [moved] = (await log(ann, a, kind="member", action="update"))["items"]
    assert moved["changes"] == {"role": ["preset:sales", "preset:viewer"]}


async def test_ac_iam_67_filters(api):
    a, ann = await api.company("A", ANN)
    roles = [await new_role(ann, a, name) for name in ("Day shift", "Night shift")]
    bob = await api.add(a, ann, BOB, "viewer")
    await bob.sign_in(BOB)
    for role in roles:
        await ann.inside(a, "PATCH", f"/roles/{role}", {"permissions": ["members:read"]})
    people = (await ann.inside(a, "GET", "/action-log/people")).json()
    assert [p["name"] for p in people] == ["Ann", "Bob"]
    today = datetime.now(ZoneInfo("Asia/Bangkok")).date()
    wanted = {"actor": people[0]["id"], "action": "update", "since": today, "until": today}
    found = await log(ann, a, **wanted)
    assert [e["record_name"] for e in found["items"]] == ["Night shift", "Day shift"]
    assert (found["total"], found["more"]) == (2, False)
    assert await entries(ann, a, q="shift %26%26 -day", action="update") == [
        ("update", "role", "Night shift")
    ]
    tomorrow = today + timedelta(days=1)
    assert await entries(ann, a, since=tomorrow) == []
    assert await entries(ann, a, actor="nobody") == []
    # the day is one in Thailand: 17:00 UTC is midnight there
    await api.sql(
        "UPDATE mrp.action_log SET at = '2026-12-30T17:00Z' WHERE record_name = 'Day shift'"
    )
    assert await entries(ann, a, until="2026-12-30", q="Day", since="2026-12-30") == []
    assert len(await entries(ann, a, until="2026-12-31", q="Day", since="2026-12-31")) == 2


async def test_ac_iam_68_only_records_that_the_reader_may_see(api):
    a, ann = await api.company("A", ANN)
    only_members = await new_role(ann, a, "Office", ["members:read"])
    bob = await api.add(a, ann, BOB, only_members)
    everything, visible = await log(ann, a, page_size=200), await log(bob, a, page_size=200)
    kinds = [e["record_kind"] for e in everything["items"]]
    assert "role" in kinds
    assert visible["total"] == len([k for k in kinds if k != "role"])
    assert "role" not in {e["record_kind"] for e in visible["items"]}
    asked = await log(bob, a, kind="role")
    assert (asked["items"], asked["total"]) == ([], 0)


async def test_ac_iam_69_needs_the_right_to_see_members(api):
    a, ann = await api.company("A", ANN)
    bob = await api.add(a, ann, BOB, "sales")
    for path in ("/action-log", "/action-log/people"):
        assert code_of(await bob.inside(a, "GET", path)) == (403, "forbidden")


async def test_ac_iam_70_a_former_member_keeps_the_name(api):
    a, ann = await api.company("A", ANN)
    bob = await api.add(a, ann, BOB, "administrator")
    await new_role(bob, a, "Night shift")
    member = await api.member_id(a, ann, BOB)
    assert (await ann.inside(a, "DELETE", f"/members/{member}")).status_code == 204
    people = {p["name"]: p["id"] for p in (await ann.inside(a, "GET", "/action-log/people")).json()}
    found = await log(ann, a, actor=people["Bob"], kind="role")
    assert [(e["actor_name"], e["record_name"]) for e in found["items"]] == [("Bob", "Night shift")]


async def test_ac_iam_71_only_this_company(api):
    a, ann = await api.company("A", ANN)
    b, bob = await api.company("B", BOB)
    await api.add(b, bob, ANN, "administrator")
    await new_role(bob, b, "Only in B")
    assert await entries(ann, a, q="Only") == []
    assert len(await entries(ann, b, q="Only")) == 1
    people = (await ann.inside(a, "GET", "/action-log/people")).json()
    assert [p["name"] for p in people] == ["Ann"]


async def test_odd_filters_are_no_errors(api):
    a, ann = await api.company("A", ANN)
    assert (await log(ann, a, q="%00"))["total"] > 0
    for query in ("until=9999-12-31", "since=0001-01-01", "action=fly", "kind=table"):
        assert (await ann.inside(a, "GET", f"/action-log?{query}")).status_code == 422
    assert (await log(ann, a, since="1900-01-01", until="2999-12-31"))["total"] > 0


async def test_no_role_can_look_like_a_preset_one(api):
    a, ann = await api.company("A", ANN)
    body = {"name": "Preset:sales", "permissions": []}
    for method, path in (("POST", "/roles"), ("PATCH", f"/roles/{a.roles['sales']}")):
        refused = await ann.inside(a, method, path, body)
        assert (refused.status_code, refused.json()["fields"]) == (422, ["name"])


async def test_a_replaced_invitation_is_recorded(api):
    operator = await api.operator()
    body = {"name": "A", "administrator_email": BOB}
    a = (await operator.post("/admin/companies", json=body)).json()["id"]
    again = await operator.post(f"/admin/companies/{a}/invitation", json={"email": ANN})
    ann = await api.join(again.json()["link"], ANN)
    assert await entries(ann, a, kind="invitation") == [
        ("create", "invitation", ANN),
        ("delete", "invitation", BOB),
        ("create", "invitation", BOB),
    ]


async def test_bulk_statements_need_an_entry_too(db, companies):
    with company_scope(companies.a), pytest.raises(RuntimeError, match="role was changed without"):
        async with db.begin() as session:
            await session.execute(delete(Role))
