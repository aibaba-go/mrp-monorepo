"""What every module uses: lists, versions, submissions, numbers, events."""

import asyncio
import uuid

import pytest
from sqlalchemy import func, select, text

from app.core import numbers
from app.core.errors import AppError
from app.core.events import Events
from app.core.jobs.registry import JobRegistry
from app.core.lists import ListQuery, read_page
from app.core.numbers import change_series, take_number
from app.core.once import EVENT_LIFE, Submission, first_time, submission
from app.core.tenancy import company_scope
from app.main import create_app
from app.workers.loop import Worker, WorkerOptions
from tests.demo_tables import DemoItem
from tests.integration.conftest import code_of
from tests.integration.test_access import all_routes

ANN, BOB = "ann@example.com", "bob@example.com"
OFFICE = {"name": "Office", "permissions": ["members:read"]}

# ---- lists


async def names(db, query: str, *, page=1, size=50, sort=None) -> tuple[list[str], int]:
    async with db.begin() as session:
        rows, total, _ = await read_page(
            session,
            select(DemoItem),
            ListQuery(page, size, sort, query),
            sortable={"number": DemoItem.number, "group": func.left(DemoItem.number, 1)},
            default_sort="number",
            searched=[DemoItem.number],
            row_id=DemoItem.id,
        )
    return [row[0].number for row in rows], total


async def fill(db, *values: str) -> None:
    async with db.begin() as session:
        await session.execute(text("DELETE FROM mrp.demo_item"))
        session.add_all(DemoItem(number=value) for value in values)


async def test_ac_com_01_search_signs(db, demo):
    with company_scope(demo.a):
        await fill(db, "Wooden table", "Table top", "Table leg", "Screw", "100% \\ _x")
        assert await names(db, "table && -top") == (["Table leg", "Wooden table"], 2)
        assert (await names(db, "table && (-top"))[1] == 2
        assert (await names(db, "(leg || screw)"))[0] == ["Screw", "Table leg"]
        assert (await names(db, "wood%le"))[0] == ["Wooden table"]
        assert (await names(db, "\\"))[0] == ["100% \\ _x"]
        assert (await names(db, '""'))[0] == []
        assert (await names(db, "  "))[1] == 5


async def test_ac_com_02_pages_never_overlap(db, demo):
    with company_scope(demo.a):
        await fill(db, *(f"{'A' if n < 30 else 'B'}{n:03}" for n in range(120)))
        for sort in ("group", "-group", "number"):
            pages = [await names(db, "", page=p, size=50, sort=sort) for p in (1, 2, 3)]
            assert [len(found) for found, _ in pages] == [50, 50, 20]
            assert {total for _, total in pages} == {120}
            assert len({n for found, _ in pages for n in found}) == 120


async def test_ac_com_37_what_a_list_cannot_do(api):
    a, ann = await api.company("A", ANN)
    for query, field in (("sort=ip", "sort"), ("page_size=500", "page_size"), ("page=0", "page")):
        response = await ann.inside(a, "GET", f"/action-log?{query}")
        assert response.status_code == 422
        assert response.json()["fields"] == [field]


# ---- two people edit the same record


async def test_ac_com_05_the_second_one_is_refused(api):
    a, ann = await api.company("A", ANN)
    bob = await api.add(a, ann, BOB, "administrator")
    role = (await ann.inside(a, "POST", "/roles", OFFICE)).json()
    path, loaded = f"/roles/{role['id']}", f'"{role["version"]}"'
    rights = {"permissions": ["members:read", "roles:read"]}
    saved = await ann.inside(a, "PATCH", path, rights, If_Match=loaded)
    assert saved.json()["version"] == role["version"] + 1
    refused = await bob.inside(a, "PATCH", path, {"name": "Bureau"}, If_Match=loaded)
    assert code_of(refused) == (409, "version_conflict")
    details = refused.json()["details"]
    assert (details["actor"], details["name"]) == ("member", "Ann")
    assert code_of(await bob.inside(a, "DELETE", path, If_Match=loaded)) == code_of(refused)
    # AC-COM-38: with the present version, only what Bob has changed is written
    again = await bob.inside(a, "PATCH", path, {"name": "Bureau"}, If_Match='"2"')
    assert (again.json()["name"], again.json()["permissions"]) == ("Bureau", rights["permissions"])


async def test_two_saves_at_the_same_moment(api):
    a, ann = await api.company("A", ANN)
    role = (await ann.inside(a, "POST", "/roles", OFFICE)).json()
    changes = [
        ann.inside(a, "PATCH", f"/roles/{role['id']}", {"name": f"Office {n}"}, If_Match='"1"')
        for n in range(5)
    ]
    results = await asyncio.gather(*changes)
    assert sorted(r.status_code for r in results) == [200, 409, 409, 409, 409]


async def test_ac_com_39_without_a_version(api):
    a, ann = await api.company("A", ANN)
    role = (await ann.inside(a, "POST", "/roles", OFFICE)).json()
    for method, sent in (("PATCH", None), ("DELETE", None), ("DELETE", "1"), ("DELETE", "*")):
        response = await ann.inside(a, method, f"/roles/{role['id']}", {}, If_Match=sent)
        assert code_of(response) == (428, "version_required")


# ---- the same submission twice


async def test_ac_plat_55_the_answer_got_lost(api):
    a, ann = await api.company("A", ANN)
    key = str(uuid.uuid4())
    first = await ann.inside(a, "POST", "/roles", OFFICE, Idempotency_Key=key)
    second = await ann.inside(a, "POST", "/roles", OFFICE, Idempotency_Key=key)
    assert (second.status_code, second.json()) == (201, first.json())
    log = (await ann.inside(a, "GET", "/action-log?kind=role&action=create")).json()
    assert log["total"] == 1
    # another press of the button is another submission
    assert code_of(await ann.inside(a, "POST", "/roles", OFFICE)) == (409, "name_taken")
    # and what was deleted meanwhile does not come back
    await ann.inside(a, "DELETE", f"/roles/{first.json()['id']}")
    third = await ann.inside(a, "POST", "/roles", OFFICE, Idempotency_Key=key)
    assert code_of(third) == (404, "not_found")


async def test_ac_plat_56_both_at_the_same_moment(api):
    a, ann = await api.company("A", ANN)
    other = api.browser(instance=1)
    await other.sign_in(ANN)
    key = str(uuid.uuid4())
    sent = [
        person.inside(a, "POST", "/roles", OFFICE, Idempotency_Key=key)
        for person in (ann, other) * 5
    ]
    answers = await asyncio.gather(*sent)
    assert {r.status_code for r in answers} == {201}
    assert len({r.json()["id"] for r in answers}) == 1


async def test_ac_plat_57_58_same_key_other_content(api):
    a, ann = await api.company("A", ANN)
    key, early = str(uuid.uuid4()), {**OFFICE, "name": "Early shift"}
    await ann.inside(a, "POST", "/roles", OFFICE, Idempotency_Key=key)
    reused = await ann.inside(a, "POST", "/roles", early, Idempotency_Key=key)
    assert code_of(reused) == (409, "submission_reused")
    # AC-PLAT-58: a refused submission does not use up its key
    key = str(uuid.uuid4())
    refused = await ann.inside(a, "POST", "/roles", OFFICE, Idempotency_Key=key)
    assert code_of(refused) == (409, "name_taken")
    assert (await ann.inside(a, "POST", "/roles", early, Idempotency_Key=key)).status_code == 201


async def test_ac_plat_59_key_of_another_person_or_company(api):
    a, ann = await api.company("A", ANN)
    b, bob = await api.company("B", BOB)
    await api.add(b, bob, ANN, "administrator")
    await api.add(a, ann, BOB, "administrator")
    key = str(uuid.uuid4())
    first = await ann.inside(a, "POST", "/roles", OFFICE, Idempotency_Key=key)
    by_bob = await bob.inside(a, "POST", "/roles", OFFICE, Idempotency_Key=key)
    assert code_of(by_bob) == (409, "name_taken")
    in_b = await ann.inside(b, "POST", "/roles", OFFICE, Idempotency_Key=key)
    assert in_b.status_code == 201 and in_b.json()["id"] != first.json()["id"]


async def test_a_key_counts_for_24_hours(api):
    a, ann = await api.company("A", ANN)
    key = str(uuid.uuid4())
    await ann.inside(a, "POST", "/roles", OFFICE, Idempotency_Key=key)
    await api.sql("UPDATE mrp.done_once SET created_at = now() - interval '25 hours'")
    late = await ann.inside(a, "POST", "/roles", OFFICE, Idempotency_Key=key)
    assert code_of(late) == (409, "name_taken")


async def test_ac_plat_60_without_a_key(api):
    a, ann = await api.company("A", ANN)
    refused = await ann.inside(a, "POST", "/roles", OFFICE, Idempotency_Key=None)
    assert code_of(refused) == (400, "submission_required")
    wrong = await ann.inside(a, "POST", "/roles", OFFICE, Idempotency_Key="again")
    assert wrong.status_code == 422


# Creating without a key, and why.
WITHOUT_KEY = {
    "invite": "its link is shown once; a repeat answers already_invited",
    "createImport": "only keeps a table for 30 days; what it leads to is saved with keys",
}


def creates_without_key(app) -> set[str]:
    def calls(dependant):
        for child in dependant.dependencies:
            yield child.call
            yield from calls(child)

    found = set()
    for route in all_routes(app.routes):
        used = list(calls(route.dependant))
        in_company = any(getattr(call, "permissions", None) for call in used)
        if in_company and route.status_code == 201 and submission not in used:
            found.add(route.operation_id)
    return found


def test_ac_plat_60_every_creating_endpoint_needs_a_key(settings):
    assert creates_without_key(create_app(settings)) == WITHOUT_KEY.keys()


# ---- numbers


@pytest.fixture
def orders(monkeypatch):
    monkeypatch.setitem(numbers.PREFIXES, "demo", "CO")


async def has_number(session, number: str) -> bool:
    statement = select(DemoItem.id).where(DemoItem.number == number)
    return (await session.execute(statement)).first() is not None


async def create(db, number: str | None = None) -> str:
    number = number or await take_number(db, "demo", has_number)
    async with db.begin() as session:
        session.add(DemoItem(number=number))
    return number


async def test_ac_set_04_other_settings(db, demo, orders):
    with company_scope(demo.a):
        assert [await create(db) for _ in range(5)][-1] == "CO00005"
        async with db.begin() as session:
            await change_series(session, "demo", "SO-", 4, 200)
        assert await create(db) == "SO-0200"
        assert (await names(db, "CO00005"))[1] == 1


async def test_used_numbers_never_come_back(db, demo, orders):
    with company_scope(demo.a):
        for _ in range(10):
            await create(db)
        with pytest.raises(AppError):
            async with db.begin() as session:
                await change_series(session, "demo", "CO", 5, 5)
        async with db.begin() as session:
            await change_series(session, "demo", "C", 5, 5)  # another prefix: other numbers
        assert await create(db) == "C00005"


async def test_going_back_to_an_earlier_prefix(db, demo, orders):
    with company_scope(demo.a):
        for _ in range(5):
            await create(db)
        async with db.begin() as session:
            await session.execute(text("DELETE FROM mrp.demo_item"))
            await change_series(session, "demo", "X", next_number=1)
        assert await create(db) == "X00001"
        with pytest.raises(AppError):
            async with db.begin() as session:
                await change_series(session, "demo", "CO", next_number=1)
        async with db.begin() as session:
            await change_series(session, "demo", "CO")
        assert await create(db) == "CO00006"


async def test_a_number_can_outgrow_its_width(db, demo, orders):
    with company_scope(demo.a):
        async with db.begin() as session:
            await change_series(session, "demo", "A", 2, 99)
        assert [await create(db), await create(db)] == ["A99", "A100"]


async def test_ac_set_05_many_at_the_same_moment(db, demo, orders):
    async def fifty():
        return [await create(db) for _ in range(50)]

    with company_scope(demo.a):
        first, second = await asyncio.gather(fifty(), fifty())
    assert len({*first, *second}) == 100


async def test_ac_set_09_typed_numbers(db, demo, orders):
    with company_scope(demo.a):
        for _ in range(5):
            await create(db)
        await create(db, "CO00006")
        with pytest.raises(Exception, match="uq_demo_item"):
            await create(db, "CO00006")
        assert await create(db) == "CO00007"


async def test_ac_set_10_each_company_counts_for_itself(db, demo, orders):
    for company in (demo.a, demo.b):
        with company_scope(company):
            assert await create(db) == "CO00001"


async def test_ac_set_11_nobody_waits(db, demo, orders):
    with company_scope(demo.a):
        slow = await take_number(db, "demo", has_number)
        async with db.begin() as session:
            session.add(DemoItem(number=slow))
            await session.flush()
            assert await asyncio.wait_for(create(db), 2) == "CO00002"
            await session.rollback()
        assert await create(db) == "CO00003"


# ---- events


@pytest.fixture
async def listeners(db, queue):
    """An event "demo.saved" with two subscribers. `first` fails as often as `failures` says."""

    class Listeners:
        events = Events()
        failures = 0
        seen: list[tuple[str, str]] = []

        async def first(self, session, payload):
            await self.write(session, "first", payload)
            if self.failures:
                self.failures -= 1
                raise OSError("out of order")

        async def second(self, session, payload):
            await self.write(session, "second", payload)

        async def write(self, session, who, payload):
            session.add(DemoItem(number=f"{who} {payload['id']}"))
            await session.flush()

        async def work(self, times: int = 10):
            for _ in range(times):
                await self.worker.run_once()

    found = Listeners()
    found.events.subscribe("demo.saved", "first", found.first)
    found.events.subscribe("demo.saved", "second", found.second)
    registry = JobRegistry()
    found.events.register_jobs(registry)
    found.worker = Worker(queue, db, registry, WorkerOptions(retry_base_seconds=0))
    return found


async def results(db) -> list[str]:
    return [n for n in (await names(db, "first || second"))[0]]


async def test_ac_plat_61_only_what_was_saved(db, demo, listeners):
    with company_scope(demo.a):
        with pytest.raises(OSError):
            async with db.begin() as session:
                await listeners.events.publish(session, "demo.saved", {"id": "lost"})
                raise OSError
        async with db.begin() as session:
            await listeners.events.publish(session, "demo.saved", {"id": "kept"})
        assert await results(db) == []  # not before the change is saved
    await listeners.work()
    with company_scope(demo.a):
        assert await results(db) == ["first kept", "second kept"]
    with company_scope(demo.b):
        assert await results(db) == []


async def test_ac_plat_62_one_subscriber_fails(db, demo, listeners, admin_engine):
    listeners.failures = 2
    with company_scope(demo.a):
        async with db.begin() as session:
            await listeners.events.publish(session, "demo.saved", {"id": "x"})
    await listeners.work()
    with company_scope(demo.a):
        assert await results(db) == ["first x", "second x"]
    listeners.failures = 100
    with company_scope(demo.a):
        async with db.begin() as session:
            await listeners.events.publish(session, "demo.saved", {"id": "y"})
    await listeners.work()
    with company_scope(demo.a):
        assert await results(db) == ["first x", "second x", "second y"]
    async with admin_engine.connect() as conn:
        failed = await conn.execute(text("SELECT kind FROM mrp.job WHERE status = 'failed'"))
        assert failed.scalars().all() == ["event:demo.saved:first"]


async def test_ac_plat_63_a_repeat_has_no_effect(db, demo, listeners, admin_engine):
    with company_scope(demo.a):
        async with db.begin() as session:
            await listeners.events.publish(session, "demo.saved", {"id": "x"})
    await listeners.work()
    async with admin_engine.begin() as conn:  # as if the workers died before they said "done"
        await conn.execute(text("UPDATE mrp.job SET status = 'queued', finished_at = NULL"))
    await listeners.work()
    with company_scope(demo.a):
        assert await results(db) == ["first x", "second x"]


async def test_forgetting_old_marks_makes_nobody_wait(db, demo, admin_engine):
    with company_scope(demo.a):
        async with db.begin() as session:
            await first_time(session, "event", uuid.uuid4(), EVENT_LIFE)
        async with admin_engine.begin() as conn:
            await conn.execute(
                text("UPDATE mrp.done_once SET created_at = now() - interval '1 year'")
            )
        async with db.begin() as slow, db.begin() as other:
            assert await first_time(slow, "event", uuid.uuid4(), EVENT_LIFE)
            assert await asyncio.wait_for(first_time(other, "event", uuid.uuid4(), EVENT_LIFE), 2)


def test_submission_scope_names_the_person():
    person = uuid.uuid4()
    assert Submission(person, uuid.uuid4(), b"").scope == f"user:{person}"


async def test_reading_past_the_end(api):
    a, ann = await api.company("A", ANN)
    page = (await ann.inside(a, "GET", "/action-log?page=99")).json()
    assert page["items"] == [] and page["total"] > 0


def test_errors_must_be_listed():
    with pytest.raises(ValueError):
        AppError(400, "x", "error.not_listed")
