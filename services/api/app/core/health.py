"""Liveness and readiness (FR-PLAT-01, FR-PLAT-08).

Live: the process runs. Ready: it may receive requests — the database answers and the process
is not draining. The deploy script sends SIGUSR1 before stopping an instance, so the proxy
stops choosing it while it still serves the requests that are on their way.
"""

import asyncio
import signal
from typing import Literal

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.db import check_database

router = APIRouter(prefix="/api/v1/health", tags=["health"])


class LiveResponse(BaseModel):
    status: Literal["ok"]


class ReadyResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    version: str
    database: Literal["ok", "error"]
    draining: bool


@router.get("/live", operation_id="getLive")
async def live() -> LiveResponse:
    return LiveResponse(status="ok")


@router.get(
    "/ready",
    operation_id="getReady",
    response_model=ReadyResponse,
    responses={503: {"model": ReadyResponse, "description": "Do not send requests here"}},
)
async def ready(request: Request) -> JSONResponse:
    state = request.app.state
    database_ok = await check_database(getattr(state, "engine", None))
    draining: bool = state.draining
    ok = database_ok and not draining
    body = ReadyResponse(
        status="ok" if ok else "unavailable",
        version=state.settings.app_version,
        database="ok" if database_ok else "error",
        draining=draining,
    )
    return JSONResponse(status_code=200 if ok else 503, content=body.model_dump())


def install_drain_signal(app: FastAPI) -> None:
    """SIGUSR1 → not ready. Windows has no SIGUSR1; draining is for servers only."""
    sig = getattr(signal, "SIGUSR1", None)
    if sig is None:
        return

    def drain() -> None:
        app.state.draining = True

    asyncio.get_running_loop().add_signal_handler(sig, drain)
