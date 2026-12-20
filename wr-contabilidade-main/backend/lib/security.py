"""Shared password hashing, cookie-session tokens and login lockout (admin + client logins)."""

import os
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import HTTPException, Request, Response
from passlib.hash import pbkdf2_sha256

from lib.db import db

SESSION_HOURS = 12
MAX_FAILS = 5
LOCK_MINUTES = 15

hash_password = pbkdf2_sha256.hash
verify_password = pbkdf2_sha256.verify


def _secret() -> str:
    return os.environ["JWT_SECRET"]


def issue_session(response: Response, cookie: str, sub: str, role: str) -> None:
    exp = datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)
    token = jwt.encode({"sub": sub, "role": role, "exp": exp}, _secret(), algorithm="HS256")
    response.set_cookie(cookie, token, max_age=SESSION_HOURS * 3600, httponly=True, secure=True, samesite="lax", path="/")


def clear_session(response: Response, cookie: str) -> None:
    response.delete_cookie(cookie, path="/", secure=True, httponly=True, samesite="lax")


def read_session(request: Request, cookie: str, role: str) -> str:
    """Return the session subject, or raise 401 when missing/invalid/wrong role."""
    token = request.cookies.get(cookie)
    if not token:
        raise HTTPException(status_code=401, detail="Não autenticado")
    try:
        payload = jwt.decode(token, _secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada")
    if payload.get("role") != role:
        raise HTTPException(status_code=401, detail="Sessão inválida")
    return payload["sub"]


async def check_lockout(key: str) -> None:
    since = datetime.now(timezone.utc) - timedelta(minutes=LOCK_MINUTES)
    if await db.login_attempts.count_documents({"key": key, "at": {"$gte": since}}) >= MAX_FAILS:
        raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde 15 minutos e tente novamente.")


async def record_fail(key: str) -> None:
    await db.login_attempts.insert_one({"key": key, "at": datetime.now(timezone.utc)})


async def clear_fails(key: str) -> None:
    await db.login_attempts.delete_many({"key": key})
