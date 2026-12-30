"""Companies, members, roles and invitations (FR-IAM-05 to 09)."""

import asyncio

from app.modules.identity import repository
from tests.integration.conftest import PASSWORD, UNKNOWN_ID, code_of, token_of

ANN, BOB, EVE = "ann@example.com", "bob@example.com", "eve@example.com"
NOT_FOUND = (404, "not_found")
FORBIDDEN = (403, "forbidden")
LINK_INVALID = (410, "link_invalid")
LAST = (409, "last_administrator")
MORE_RIGHTS = (403, "more_rights_than_own")


async def emails(person, company) -> list[str]:
    response = await person.inside(company, "GET", "/members")
    assert response.status_code == 200, response.text
    return sorted(m["email"] for m in response.json())


async def custom_role(person, company, name, permissions) -> str:
    body = {"name": name, "permissions": permissions}
    response = await person.inside(company, "POST", "/roles", body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def test_ac_iam_25_two_companies_in_two_tabs(api):
    a, ann = await api.company("A", ANN)
    b, bob = await api.company("B", BOB)
    await api.add(b, bob, ANN, "administrator")
    await api.add(a, ann, EVE, "viewer")
    reads = [emails(ann, company) for company in [a, b] * 10]
    results = await asyncio.gather(*reads)
    assert results == [[ANN, EVE], [ANN, BOB]] * 10


async def test_ac_iam_26_companies_that_cannot_be_opened(api):
    a, ann = await api.company("A", ANN)
    c, _ = await api.company("C", BOB)
    d, dan = await api.company("D", "dan@example.com")
    e, eve = await api.company("E", EVE)
    for company, administrator in ((d, dan), (e, eve)):
        await api.add(company, administrator, ANN, "viewer")
    member = await api.member_id(d, dan, ANN)
    await dan.inside(d, "PATCH", f"/members/{member}", {"status": "inactive"})
    await (await api.operator()).post(f"/admin/companies/{e.id}/suspend")

    answers = []
    for company_id in (c.id, d.id, e.id, UNKNOWN_ID, "not-an-id"):
        response = await ann.inside(company_id, "GET", "/members")
        answers.append({**response.json(), "request_id": "", "status": response.status_code})
    assert answers == [answers[0]] * 5
    assert (answers[0]["status"], answers[0]["code"]) == NOT_FOUND
    assert (await ann.inside(a, "GET", "/members")).status_code == 200
    assert code_of(await ann.get("/members")) == (400, "company_required")


async def test_ac_iam_27_my_companies(api):
    a, ann = await api.company("A", ANN)
    b, bob = await api.company("B", BOB)
    d, dan = await api.company("D", "dan@example.com")
    await api.add(b, bob, ANN, "sales")
    await api.add(d, dan, ANN, "viewer")
    member = await api.member_id(d, dan, ANN)
    await dan.inside(d, "PATCH", f"/members/{member}", {"status": "inactive"})
    companies = (await ann.get("/me")).json()["companies"]
    assert [(c["name"], c["role"]["preset"]) for c in companies] == [
        ("A", "administrator"),
        ("B", "sales"),
    ]
    assert "members:delete" in companies[0]["permissions"]
    assert companies[1]["permissions"] == [
        "boms:read",
        "customer_orders:create",
        "customer_orders:delete",
        "customer_orders:read",
        "customer_orders:update",
        "customers:create",
        "customers:delete",
        "customers:read",
        "customers:update",
        "feedback:create",
        "feedback:delete",
        "feedback:read",
        "feedback:update",
        "inquiries:create",
        "inquiries:delete",
        "inquiries:read",
        "inquiries:update",
        "items:read",
        "manufacturing_orders:read",
        "prices:read",
        "prices:update",
        "purchase_orders:read",
        "quotations:create",
        "quotations:delete",
        "quotations:read",
        "quotations:update",
        "shipments:create",
        "shipments:delete",
        "shipments:read",
        "shipments:update",
        "stock:read",
    ]


async def test_ac_iam_28_members_of_this_company_only(api):
    a, ann = await api.company("A", ANN)
    b, bob = await api.company("B", BOB)
    await api.add(b, bob, ANN, "viewer")
    [me] = (await ann.inside(a, "GET", "/members")).json()
    assert (me["email"], me["role"]["preset"]) == (ANN, "administrator")


async def test_ac_iam_29_new_person_accepts(api, mailer):
    a, ann = await api.company("A", ANN)
    mailer.sent.clear()
    body = {"email": "BOB@example.com", "role_id": a.roles["sales"]}
    invited = (await ann.inside(a, "POST", "/invitations", body)).json()
    assert invited["email_sent"] is True
    [(to, text)] = mailer.sent
    assert to == BOB and invited["link"] in text
    assert invited["link"].startswith("http://test/invitation#token=")

    bob = await api.join(invited["link"], BOB)
    [company] = (await bob.get("/me")).json()["companies"]
    assert (company["name"], company["role"]["preset"]) == ("A", "sales")
    again = {"token": token_of(invited["link"]), "name": "X", "password": PASSWORD}
    response = await api.browser().post("/auth/invitation/accept", json=again)
    assert code_of(response) == LINK_INVALID


async def test_invitation_works_without_mail(api, mailer):
    a, ann = await api.company("A", ANN)
    mailer.broken = True
    body = {"email": BOB, "role_id": a.roles["sales"]}
    invited = (await ann.inside(a, "POST", "/invitations", body)).json()
    assert invited["email_sent"] is False
    await api.join(invited["link"], BOB)


async def test_ac_iam_30_person_with_an_account_accepts(api):
    a, ann = await api.company("A", ANN)
    _, bob = await api.company("B", BOB)
    _, eve = await api.company("E", EVE)
    body = {"email": BOB, "role_id": a.roles["viewer"]}
    link = (await ann.inside(a, "POST", "/invitations", body)).json()["link"]
    accept = {"token": token_of(link), "name": "Thief", "password": "stolen-horse-1"}
    anonymous = api.browser()
    opened = await anonymous.post("/auth/invitation/open", json={"token": token_of(link)})
    assert opened.json() == {"company_name": "A", "email": BOB, "has_account": True}
    refused = await anonymous.post("/auth/invitation/accept", json=accept)
    assert code_of(refused) == (401, "sign_in_first")
    refused = await eve.post("/auth/invitation/accept", json=accept)
    assert code_of(refused) == (403, "other_account")
    assert code_of(await api.browser().sign_in(BOB, "stolen-horse-1"))[0] == 401
    assert await emails(ann, a) == [ANN]
    assert (await bob.post("/auth/invitation/accept", json=accept)).status_code == 200
    assert await emails(ann, a) == [ANN, BOB]
    assert (await bob.get("/me")).json()["name"] == "Bob"


async def test_ac_iam_10_old_invitation(api):
    a, ann = await api.company("A", ANN)
    body = {"email": BOB, "role_id": a.roles["viewer"]}
    link = (await ann.inside(a, "POST", "/invitations", body)).json()["link"]
    await api.sql("UPDATE mrp.invitation SET expires_at = expires_at - interval '8 days'")
    response = await api.browser().post("/auth/invitation/open", json={"token": token_of(link)})
    assert code_of(response) == LINK_INVALID
    assert '"A"' not in response.text
    [invitation] = (await ann.inside(a, "GET", "/invitations")).json()
    assert (invitation["email"], invitation["expired"]) == (BOB, True)


async def test_ac_iam_31_renew_and_withdraw(api):
    a, ann = await api.company("A", ANN)
    body = {"email": BOB, "role_id": a.roles["viewer"]}
    old = (await ann.inside(a, "POST", "/invitations", body)).json()["link"]
    assert code_of(await ann.inside(a, "POST", "/invitations", body)) == (409, "already_invited")
    [invitation] = (await ann.inside(a, "GET", "/invitations")).json()
    path = f"/invitations/{invitation['id']}"
    new = (await ann.inside(a, "POST", f"{path}/renew")).json()["link"]

    async def open_link(link):
        return await api.browser().post("/auth/invitation/open", json={"token": token_of(link)})

    assert code_of(await open_link(old)) == LINK_INVALID
    assert (await open_link(new)).status_code == 200
    assert (await ann.inside(a, "DELETE", path)).status_code == 204
    assert code_of(await open_link(new)) == LINK_INVALID


async def test_ac_iam_32_already_a_member(api):
    a, ann = await api.company("A", ANN)
    body = {"email": "Ann@Example.com", "role_id": a.roles["viewer"]}
    assert code_of(await ann.inside(a, "POST", "/invitations", body)) == (409, "already_member")


async def test_ac_iam_33_preset_roles(api):
    a, _ = await api.company("A", ANN)
    assert set(a.roles) == {
        "administrator",
        "manager",
        "sales",
        "engineering",
        "planning",
        "purchasing",
        "warehouse",
        "viewer",
    }


async def test_ac_iam_34_change_of_a_role_works_at_once(api):
    a, ann = await api.company("A", ANN)
    role = await custom_role(ann, a, "Office", [])
    people = [await api.add(a, ann, email, role) for email in (BOB, EVE)]
    for person in people:
        assert code_of(await person.inside(a, "GET", "/members")) == FORBIDDEN
    changed = await ann.inside(a, "PATCH", f"/roles/{role}", {"permissions": ["members:read"]})
    assert changed.status_code == 200
    for person in people:
        assert await emails(person, a) == [ANN, BOB, EVE]


async def test_ac_iam_35_changing_includes_reading(api):
    a, ann = await api.company("A", ANN)
    body = {"name": "Office", "permissions": ["members:update"]}
    role = (await ann.inside(a, "POST", "/roles", body)).json()
    assert role["permissions"] == ["members:read", "members:update"]
    unknown = {"name": "Other", "permissions": ["members:fly"]}
    assert (await ann.inside(a, "POST", "/roles", unknown)).status_code == 422
    assert code_of(await ann.inside(a, "POST", "/roles", body)) == (409, "name_taken")


async def test_ac_iam_36_no_more_rights_than_own(api):
    a, ann = await api.company("A", ANN)
    rights = [f"members:{x}" for x in ("create", "update", "delete")] + [
        f"roles:{x}" for x in ("create", "update")
    ]
    own = await custom_role(ann, a, "Office", rights)
    other = await custom_role(ann, a, "Helpers", ["members:read"])
    fewer = await custom_role(ann, a, "Trainees", [])
    bob = await api.add(a, ann, BOB, own)
    await api.add(a, ann, EVE, other)
    ids = {email: await api.member_id(a, ann, email) for email in (ANN, BOB, EVE)}
    administrator = {"role_id": a.roles["administrator"]}
    before = (await ann.inside(a, "GET", "/members")).json(), await _roles(ann, a)
    attempts = [
        ("PATCH", f"/members/{ids[BOB]}", administrator, "own_role"),
        ("PATCH", f"/members/{ids[EVE]}", administrator, "more_rights_than_own"),
        ("POST", "/invitations", {"email": "x@example.com", **administrator}, MORE_RIGHTS[1]),
        ("PATCH", f"/roles/{other}", {"permissions": ["roles:delete"]}, MORE_RIGHTS[1]),
        ("POST", "/roles", {"name": "New", "permissions": ["roles:delete"]}, MORE_RIGHTS[1]),
        ("PATCH", f"/roles/{own}", {"permissions": rights}, "own_role"),
        ("PATCH", f"/roles/{a.roles['administrator']}", {"name": "X"}, "administrator_role"),
    ]
    for method, path, body, code in attempts:
        assert code_of(await bob.inside(a, method, path, body)) == (403, code), path
    assert ((await ann.inside(a, "GET", "/members")).json(), await _roles(ann, a)) == before
    # what is within the own rights works
    moved = await bob.inside(a, "PATCH", f"/members/{ids[EVE]}", {"role_id": fewer})
    assert moved.status_code == 200


async def test_member_with_fewer_rights_cannot_act_on_an_administrator(api):
    a, ann = await api.company("A", ANN)
    await api.add(a, ann, EVE, "administrator")
    role = await custom_role(ann, a, "Office", ["members:update", "members:delete"])
    bob = await api.add(a, ann, BOB, role)
    eve_id = await api.member_id(a, ann, EVE)
    change = await bob.inside(a, "PATCH", f"/members/{eve_id}", {"status": "inactive"})
    assert code_of(change) == MORE_RIGHTS
    assert code_of(await bob.inside(a, "DELETE", f"/members/{eve_id}")) == MORE_RIGHTS


async def _roles(person, company):
    return (await person.inside(company, "GET", "/roles")).json()


async def test_ac_iam_37_role_in_use(api):
    a, ann = await api.company("A", ANN)
    used, invited, free = [await custom_role(ann, a, n, []) for n in ("Used", "Invited", "Free")]
    await api.add(a, ann, BOB, used)
    await ann.inside(a, "POST", "/invitations", {"email": EVE, "role_id": invited})
    for role in (used, invited):
        assert code_of(await ann.inside(a, "DELETE", f"/roles/{role}")) == (409, "role_in_use")
    assert (await ann.inside(a, "DELETE", f"/roles/{free}")).status_code == 204
    assert len(await _roles(ann, a)) == 10


async def test_ac_iam_38_deactivation_works_at_once(api):
    a, ann = await api.company("A", ANN)
    b, bob = await api.company("B", BOB)
    await api.add(a, ann, BOB, "viewer")
    member = await api.member_id(a, ann, BOB)
    assert await emails(bob, a) == [ANN, BOB]
    await ann.inside(a, "PATCH", f"/members/{member}", {"status": "inactive"})
    assert code_of(await bob.inside(a, "GET", "/members")) == NOT_FOUND
    assert await emails(bob, b) == [BOB]
    await ann.inside(a, "PATCH", f"/members/{member}", {"status": "active"})
    assert await emails(bob, a) == [ANN, BOB]
    assert (await ann.inside(a, "DELETE", f"/members/{member}")).status_code == 204
    assert code_of(await bob.inside(a, "GET", "/members")) == NOT_FOUND
    await api.add(a, ann, BOB, "viewer")  # and can be invited again


async def test_ac_iam_09_last_administrator(api):
    a, ann = await api.company("A", ANN)
    path = f"/members/{await api.member_id(a, ann, ANN)}"
    assert code_of(await ann.inside(a, "PATCH", path, {"status": "inactive"})) == LAST
    assert code_of(await ann.inside(a, "DELETE", path)) == LAST
    assert code_of(await ann.inside(a, "PATCH", path, {"role_id": a.roles["viewer"]})) == LAST
    await api.add(a, ann, BOB, "administrator")
    assert (await ann.inside(a, "DELETE", path)).status_code == 204


async def test_ac_iam_39_two_administrators_at_the_same_moment(api, monkeypatch):
    original = repository.lock_administrators

    async def slowly(db):
        count = await original(db)
        await asyncio.sleep(0.3)  # both requests have counted, unless one had to wait
        return count

    monkeypatch.setattr(repository, "lock_administrators", slowly)
    a, ann = await api.company("A", ANN)
    bob = await api.add(a, ann, BOB, "administrator")
    ids = {email: await api.member_id(a, ann, email) for email in (ANN, BOB)}
    off = {"status": "inactive"}
    results = await asyncio.gather(
        ann.inside(a, "PATCH", f"/members/{ids[BOB]}", off),
        bob.inside(a, "PATCH", f"/members/{ids[ANN]}", off),
    )
    assert [r.status_code for r in results].count(200) == 1
    active = "SELECT count(*) FROM mrp.membership WHERE status = 'active'"
    assert (await api.sql(active))[0][0] == 1


async def test_ac_iam_40_viewer_can_only_read(api):
    a, ann = await api.company("A", ANN)
    bob = await api.add(a, ann, BOB, "viewer")
    member = await api.member_id(a, bob, ANN)
    change = await bob.inside(a, "PATCH", f"/members/{member}", {"status": "inactive"})
    assert code_of(change) == FORBIDDEN
    assert await emails(ann, a) == [ANN, BOB]


async def assignable(person, company) -> list[str]:
    response = await person.inside(company, "GET", "/roles/assignable")
    assert response.status_code == 200, response.text
    assert all("permissions" not in role for role in response.json())
    return sorted(role["preset"] or role["name"] for role in response.json())


async def test_ac_iam_56_assignable_roles_without_seeing_roles(api):
    company, ann = await api.company("A", ANN)
    await custom_role(ann, company, "Remover", ["members:delete"])
    await custom_role(ann, company, "Trainee", [])
    inviter = await custom_role(ann, company, "Inviter", ["members:create"])
    bob = await api.add(company, ann, BOB, inviter)
    found = await assignable(bob, company)
    assert found == ["Inviter", "Trainee"]  # and none that may do more
    assert code_of(await bob.inside(company, "GET", "/roles")) == FORBIDDEN
    # exactly these are accepted in an invitation
    for role in (await ann.inside(company, "GET", "/roles")).json():
        body = {"email": f"{role['id']}@example.com", "role_id": role["id"]}
        invited = await bob.inside(company, "POST", "/invitations", body)
        name = role["preset"] or role["name"]
        assert (invited.status_code == 201) == (name in found), name


async def test_ac_iam_57_assignable_roles_need_a_permission(api):
    company, ann = await api.company("A", ANN)
    bob = await api.add(company, ann, BOB, "viewer")
    assert code_of(await bob.inside(company, "GET", "/roles/assignable")) == FORBIDDEN
    changer = await custom_role(ann, company, "Changer", ["members:update"])
    eve = await api.add(company, ann, EVE, changer)
    assert await assignable(eve, company) == ["Changer"]


async def test_ac_iam_58_assignable_roles_of_this_company_only(api):
    a, ann = await api.company("A", ANN)
    b, bob = await api.company("B", BOB)
    await api.add(b, bob, ANN, "administrator")
    await custom_role(ann, b, "Night shift", [])
    assert "Night shift" in await assignable(ann, b)
    assert "Night shift" not in await assignable(ann, a)
