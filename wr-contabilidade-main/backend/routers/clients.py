"""Client accounts: admin-managed CRUD (/api/admin/clients) and client login (/api/client/*)."""

import uuid
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, Response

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
from models.auth import LoginRequest
from models.clients import ClientCreate, ClientMe, ClientOut, ClientUpdate
from routers.auth import current_admin

router = APIRouter()

CLIENT_COOKIE = "wr_client_session"
PUBLIC_FIELDS = {"_id": 0, "password_hash": 0, "username_lower": 0}


def _out(doc: dict) -> ClientOut:
    created = doc["created_at"]
    if created.tzinfo is None:
        doc["created_at"] = created.replace(tzinfo=timezone.utc)
    return ClientOut(**doc)


async def _username_taken(username: str, exclude_id: str | None = None) -> bool:
    query: dict = {"username_lower": username.lower()}
    if exclude_id:
        query["id"] = {"$ne": exclude_id}
    return await db.clients.find_one(query, {"_id": 1}) is not None


# ---- Admin: manage clients ----

@router.get("/admin/clients", response_model=List[ClientOut])
async def list_clients(_: str = Depends(current_admin)):
    docs = await db.clients.find({}, PUBLIC_FIELDS).sort("name_lower", 1).to_list(5000)
    return [_out(d) for d in docs]


@router.post("/admin/clients", response_model=ClientOut, status_code=201)
async def create_client(body: ClientCreate, _: str = Depends(current_admin)):
    username = body.username.strip()
    if await _username_taken(username):
        raise HTTPException(status_code=409, detail="Este usuário já está em uso")
    doc = {
        "id": str(uuid.uuid4()),
        "name": body.name.strip(),
        "name_lower": body.name.strip().lower(),
        "username": username,
        "username_lower": username.lower(),
        "password_hash": hash_password(body.password),
        "cnpj": body.cnpj.strip(),
        "email": body.email.strip(),
        "phone": body.phone.strip(),
        "active": True,
        "created_at": datetime.now(timezone.utc),
    }
    await db.clients.insert_one(doc)
    return _out({k: v for k, v in doc.items() if k not in ("_id", "password_hash", "username_lower")})


@router.patch("/admin/clients/{id}", response_model=ClientOut)
async def update_client(id: str, body: ClientUpdate, _: str = Depends(current_admin)):
    changes: dict = {}
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    for field in ("cnpj", "email", "phone"):
        if field in data:
            changes[field] = data[field].strip()
    if "name" in data:
        changes["name"] = data["name"].strip()
        changes["name_lower"] = changes["name"].lower()
    if "username" in data:
        username = data["username"].strip()
        if await _username_taken(username, exclude_id=id):
            raise HTTPException(status_code=409, detail="Este usuário já está em uso")
        changes["username"] = username
        changes["username_lower"] = username.lower()
    if "password" in data:
        changes["password_hash"] = hash_password(data["password"])
    if "active" in data:
        changes["active"] = data["active"]
    if changes:
        result = await db.clients.update_one({"id": id}, {"$set": changes})
        if result.matched_count == 0:
            raise HTTPException(status_code=404, detail="Cliente não encontrado")
    doc = await db.clients.find_one({"id": id}, PUBLIC_FIELDS)
    if not doc:
        raise HTTPException(status_code=404, detail="Cliente não encontrado")
    return _out(doc)


@router.delete("/admin/clients/{id}")
async def delete_client(id: str, _: str = Depends(current_admin)):
    # Explicit admin action ("Excluir" + confirmation), filtered to one record by id.
    result = await db.clients.delete_one({"id": id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Cliente não encontrado")
    return {"ok": True}


# ---- Client: login to Área do cliente ----

@router.post("/client/login", response_model=ClientMe)
async def client_login(body: LoginRequest, response: Response):
    username = body.username.strip().lower()
    key = "client:" + username
    await check_lockout(key)
    doc = await db.clients.find_one({"username_lower": username})
    if not doc or not verify_password(body.password, doc["password_hash"]):
        await record_fail(key)
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos")
    if not doc.get("active", True):
        raise HTTPException(status_code=403, detail="Cadastro desativado. Fale com a WR Contabilidade.")
    await clear_fails(key)
    issue_session(response, CLIENT_COOKIE, doc["id"], "client")
    return ClientMe(
        id=doc["id"],
        name=doc["name"],
        username=doc["username"],
        cnpj=doc.get("cnpj", "") or "",
        email=doc.get("email", "") or "",
        phone=doc.get("phone", "") or "",
    )


@router.get("/client/me", response_model=ClientMe)
async def client_me(request: Request):
    doc = await current_client(request)
    return ClientMe(
        id=doc["id"],
        name=doc["name"],
        username=doc["username"],
        cnpj=doc.get("cnpj", "") or "",
        email=doc.get("email", "") or "",
        phone=doc.get("phone", "") or "",
    )


async def current_client(request: Request) -> dict:
    """FastAPI dependency: the logged-in, active client record (without password), or 401."""
    client_id = read_session(request, CLIENT_COOKIE, "client")
    doc = await db.clients.find_one({"id": client_id}, PUBLIC_FIELDS)
    # Deleted or deactivated clients lose access immediately.
    if not doc or not doc.get("active", True):
        raise HTTPException(status_code=401, detail="Acesso não disponível")
    return doc


@router.post("/client/logout")
async def client_logout(response: Response):
    clear_session(response, CLIENT_COOKIE)
    return {"ok": True}
