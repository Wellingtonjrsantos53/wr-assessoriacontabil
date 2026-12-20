"""Admin cookie-session login for the WR Contabilidade admin area."""

import os
import uuid

from fastapi import APIRouter, HTTPException, Request, Response

from lib.db import db
from lib.security import (
    check_lockout,
    clear_fails,
    clear_session,
    hash_password,
    issue_session,
    read_session,
    record_fail,
    verify_password,
)
from models.auth import AdminMe, LoginRequest

router = APIRouter(prefix="/auth")

COOKIE_NAME = "wr_admin_session"


async def seed_admin() -> None:
    """Upsert the single admin from env (password stored only as a hash)."""
    username = os.environ.get("ADMIN_USERNAME")
    password = os.environ.get("ADMIN_PASSWORD")
    if not username or not password:
        return
    existing = await db.admins.find_one({"username_lower": username.lower()})
    if existing and verify_password(password, existing["password_hash"]):
        return
    await db.admins.update_one(
        {"username_lower": username.lower()},
        {
            "$set": {"username": username, "password_hash": hash_password(password)},
            "$setOnInsert": {"id": str(uuid.uuid4()), "username_lower": username.lower()},
        },
        upsert=True,
    )


def current_admin(request: Request) -> str:
    """FastAPI dependency: the logged-in admin's username, or 401."""
    return read_session(request, COOKIE_NAME, "admin")


@router.post("/login", response_model=AdminMe)
async def login(body: LoginRequest, response: Response):
    key = "admin:" + body.username.strip().lower()
    await check_lockout(key)
    admin = await db.admins.find_one({"username_lower": body.username.strip().lower()})
    if not admin or not verify_password(body.password, admin["password_hash"]):
        await record_fail(key)
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos")
    await clear_fails(key)
    issue_session(response, COOKIE_NAME, admin["username"], "admin")
    return AdminMe(username=admin["username"])


@router.get("/me", response_model=AdminMe)
async def me(request: Request):
    return AdminMe(username=current_admin(request))


@router.post("/logout")
async def logout(response: Response):
    clear_session(response, COOKIE_NAME)
    return {"ok": True}
