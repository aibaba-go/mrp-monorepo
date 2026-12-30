"""The running API with people and companies in it, used through HTTP like a browser would."""

import uuid
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from dataclasses import dataclass, field

import httpx
import pytest
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.db import create_engine, create_sessionmaker
from app.core.tenancy import company_scope
from app.integrations.email import EmailNotSent
from app.main import create_app
from app.modules.platform import service as platform
from app.workers import stock_check
from tests.conftest import TestDatabase

PASSWORD = "correct-horse-7"
OPERATOR_PASSWORD = "operator-horse-77"


class FakeMailer:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.broken = False

    async def send(self, to: str, subject: str, body: str) -> None:
        if self.broken:
            raise EmailNotSent("SMTPConnectError")
        self.sent.append((to, body))


def token_of(text_with_link: str) -> str:
    return text_with_link.split("#token=")[1].split()[0]


@dataclass
class Company:
    id: str
    name: str
    roles: dict[str, str] = field(default_factory=dict)  # preset -> id


class Person(httpx.AsyncClient):
    """A browser: keeps its cookies, and marks its requests like our pages do."""

    async def inside(self, company: Company | str, method: str, path: str, json=None, **headers):
        """Like our pages: a new key with each submission, and the present version of a role."""
        company_id = company if isinstance(company, str) else company.id
        sent = {"X-Tenant-Id": company_id}
        if method == "POST":
            sent["Idempotency-Key"] = str(uuid.uuid4())
        if method in ("PATCH", "DELETE") and path.startswith("/roles/"):
            roles = (await self.inside(company, "GET", "/roles")).json()
            versions = {r["id"]: r["version"] for r in roles if "version" in r}
            sent["If-Match"] = f'"{versions.get(path.split("/")[2], 1)}"'
        sent |= {name.replace("_", "-"): value for name, value in headers.items()}
        wanted = {name: value for name, value in sent.items() if value is not None}
        return await self.request(method, path, json=json, headers=wanted)

    async def sign_in(self, email: str, password: str = PASSWORD) -> httpx.Response:
        return await self.post("/auth/sign-in", json={"email": email, "password": password})


class Api:
    def __init__(self, apps: list[FastAPI], auth, admin: AsyncEngine) -> None:
        self.apps, self.auth, self.admin = apps, auth, admin
        self._open: list[Person] = []

    def browser(self, *, ip: str = "10.0.0.1", instance: int = 0, marked: bool = True) -> Person:
        transport = httpx.ASGITransport(
            app=self.apps[instance], client=(ip, 1), raise_app_exceptions=False
        )
        headers = {"X-Requested-With": "mrp"} if marked else {}
        person = Person(transport=transport, base_url="http://test/api/v1", headers=headers)
        self._open.append(person)
        return person

    async def close(self) -> None:
        for person in self._open:
            await person.aclose()

    def use_mailer(self, mailer: FakeMailer | None) -> None:
        for app in self.apps:
            app.state.mailer = mailer

    async def sql(self, statement: str, **values):
        async with self.admin.begin() as conn:
            result = await conn.execute(text(statement), values)
            return result.all() if result.returns_rows else None

    async def stock_differences(self, company: Company | None = None) -> list[str]:
        """What the nightly check finds, of one company or of all."""
        ids = (
            [company.id]
            if company
            else [row[0] for row in await self.sql("SELECT id::text FROM mrp.tenant")]
        )
        found: list[str] = []
        for one in ids:
            with company_scope(uuid.UUID(one)):
                differences = await stock_check.check(self.apps[0].state.sessionmaker)
            found += [f"{d.check} {d.name} {d.expected} {d.found}" for d in differences]
        return found

    async def operator(self, username: str = "ops") -> Person:
        """A platform operator who is signed in."""
        exists = await self.sql("SELECT 1 FROM mrp.operator WHERE username = :u", u=username)
        if not exists:
            await platform.create_operator(self.auth, username, OPERATOR_PASSWORD)
        person = self.browser()
        body = {"username": username, "password": OPERATOR_PASSWORD}
        assert (await person.post("/admin/auth/sign-in", json=body)).status_code == 204
        return person

    async def company(self, name: str, administrator: str) -> tuple[Company, Person]:
        """A new company, and its administrator, who has joined and is signed in."""
        operator = await self.operator()
        body = {"name": name, "administrator_email": administrator}
        created = await operator.post("/admin/companies", json=body)
        assert created.status_code == 201, created.text
        person = await self.join(created.json()["invitation"]["link"], administrator)
        company = Company(created.json()["id"], name)
        for role in (await person.inside(company, "GET", "/roles")).json():
            company.roles[role["preset"]] = role["id"]
        return company, person

    async def join(self, link: str, email: str) -> Person:
        """Opens an invitation as a new person, or signs in first when there is an account."""
        person, token = self.browser(), token_of(link)
        opened = await person.post("/auth/invitation/open", json={"token": token})
        assert opened.status_code == 200, opened.text
        body = {"token": token}
        if opened.json()["has_account"]:
            assert (await person.sign_in(email)).status_code == 204
        else:
            body |= {"name": email.split("@")[0].title(), "password": PASSWORD}
        accepted = await person.post("/auth/invitation/accept", json=body)
        assert accepted.status_code == 200, accepted.text
        return person

    async def add(self, company: Company, inviter: Person, email: str, role: str) -> Person:
        """A further member; `role` is a preset or the ID of a role."""
        body = {"email": email, "role_id": company.roles.get(role, role)}
        invited = await inviter.inside(company, "POST", "/invitations", body)
        assert invited.status_code == 201, invited.text
        return await self.join(invited.json()["link"], email)

    async def member_id(self, company: Company, reader: Person, email: str) -> str:
        members = (await reader.inside(company, "GET", "/members")).json()
        [found] = [m["id"] for m in members if m["email"] == email]
        return found


@pytest.fixture
async def api(migrated: TestDatabase, clean: None, admin_engine) -> AsyncIterator[Api]:
    """Two instances of the backend over one database."""
    engine = create_engine(migrated.auth)
    async with AsyncExitStack() as stack:
        apps = [create_app(migrated.api) for _ in range(2)]
        for app in apps:
            await stack.enter_async_context(LifespanManager(app))
        running = Api(apps, create_sessionmaker(engine), admin_engine)
        yield running
        await running.close()
    await engine.dispose()


@pytest.fixture
def mailer(api: Api) -> FakeMailer:
    fake = FakeMailer()
    api.use_mailer(fake)
    return fake


UNKNOWN_ID = str(uuid.UUID(int=0))


def code_of(response: httpx.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]
