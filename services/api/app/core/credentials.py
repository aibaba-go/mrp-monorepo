"""Passwords and secret tokens (BR-IAM-001). Neither is ever stored or logged as plain text."""

import asyncio
import hashlib
import secrets
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.errors import AppError

MIN_LENGTH = 10
MAX_LENGTH = 128

_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=1)
# Each calculation takes 64 MB: more of them at once wait here instead of filling the memory.
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="argon2")
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))
# From the 10,000 most used ones; shorter ones are refused for their length anyway.
_COMMON = frozenset(
    Path(__file__).with_name("common_passwords.txt").read_text(encoding="utf-8").split()
)


def check_new_password(
    password: str, *, not_equal: Iterable[str], minimum: int = MIN_LENGTH, field: str = "password"
) -> None:
    """422 that says why; `not_equal` holds the person's email and company names."""
    lowered = password.lower()
    if not minimum <= len(password) <= MAX_LENGTH:
        reason = "length"
    elif lowered in _COMMON:
        reason = "common"
    elif lowered in {value.lower() for value in not_equal}:
        reason = "same_as_name"
    else:
        return
    details = {"minimum": minimum, "maximum": MAX_LENGTH} if reason == "length" else None
    raise AppError(422, "weak_password", f"error.password.{reason}", [field], details)


async def hash_password(password: str) -> str:
    return await asyncio.get_running_loop().run_in_executor(_pool, _hasher.hash, password)


async def verify_password(password_hash: str | None, password: str) -> bool:
    """Without a hash (unknown account) the same work is done, so the time tells nothing."""

    def check() -> bool:
        try:
            return _hasher.verify(password_hash or _DUMMY_HASH, password) and bool(password_hash)
        except (VerificationError, InvalidHashError):
            return False

    return await asyncio.get_running_loop().run_in_executor(_pool, check)


def new_token() -> tuple[str, bytes]:
    """A secret for a cookie or link, and the hash to store."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()
