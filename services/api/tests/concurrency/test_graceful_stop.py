"""FR-PLAT-08 for one real server process: SIGUSR1 makes it "not ready" while it still answers,
and SIGTERM lets a request that is under way finish. Signals exist on Linux only."""

import asyncio
import signal
import subprocess
import sys

import httpx
import pytest

from tests.conftest import API_ROOT

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="needs Unix signals")

PORT = 18029
URL = f"http://127.0.0.1:{PORT}"
SERVER = f"""
import asyncio, uvicorn
from pydantic import SecretStr
from app.config import ApiSettings
from app.core import health
from app.main import create_app

async def database_ok(engine):
    return True

async def slow():
    await asyncio.sleep(2)
    return "finished"

health.check_database = database_ok
secret = SecretStr("x")
app = create_app(ApiSettings(db_host="x", db_name="x", db_user="x", db_password=secret,
                             db_auth_password=secret, app_host="x"))
app.add_api_route("/slow", slow)
uvicorn.run(app, port={PORT}, timeout_graceful_shutdown=30)
"""


async def wait_until_ready(client: httpx.AsyncClient) -> None:
    for _ in range(100):
        try:
            if (await client.get("/api/v1/health/ready")).status_code == 200:
                return
        except httpx.TransportError:
            pass
        await asyncio.sleep(0.1)
    pytest.fail("the server did not start")


async def test_ac_plat_20_drain_then_finish_the_request_under_way():
    server = subprocess.Popen([sys.executable, "-c", SERVER], cwd=API_ROOT)
    try:
        async with httpx.AsyncClient(base_url=URL, timeout=10) as client:
            await wait_until_ready(client)

            server.send_signal(signal.SIGUSR1)
            await asyncio.sleep(0.2)
            assert (await client.get("/api/v1/health/ready")).status_code == 503
            assert (await client.get("/api/v1/health/live")).status_code == 200

            slow = asyncio.create_task(client.get("/slow"))
            await asyncio.sleep(0.5)
            server.send_signal(signal.SIGTERM)
            await asyncio.sleep(0.5)
            async with httpx.AsyncClient(base_url=URL) as other:
                with pytest.raises(httpx.ConnectError):
                    await other.get("/api/v1/health/live")
            response = await slow
            assert (response.status_code, response.json()) == (200, "finished")
        await asyncio.to_thread(server.wait, 10)
    finally:
        server.kill()
        server.wait()
