"""Tickets (chamados): clients open/complement their own, the admin sees all and replies.
Attachments live in Emergent Object Storage; metadata in Mongo (`ticket_files`)."""

import uuid
from datetime import datetime, timezone
from typing import List
from urllib.parse import quote

import requests
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import ValidationError
from pymongo import ReturnDocument
from starlette.concurrency import run_in_threadpool

from lib.db import db
from lib.doc_categories import DOC_CATEGORIES, PAYROLL_CATEGORIES, guess_category, normalize_category
from lib.notify import notify_client_update, notify_office_new_ticket, public_base
from lib.security import read_session
from models.tickets import Ticket, TicketAdminUpdate, TicketCreate, TicketSupplement
from routers.auth import COOKIE_NAME as ADMIN_COOKIE, current_admin
from routers.clients import CLIENT_COOKIE, current_client
from storage import APP_NAME, get_object, put_object

router = APIRouter()

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_FILES = 15
MIME_TYPES = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
NO_ID = {"_id": 0}


def _parse(model, raw: str):
    try:
        return model.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False, include_context=False))


def _aware(doc: dict) -> dict:
    for k in ("created_at", "updated_at"):
        if doc.get(k) and doc[k].tzinfo is None:
            doc[k] = doc[k].replace(tzinfo=timezone.utc)
    return doc


async def _store_files(
    files: List[UploadFile],
    labels: List[str],
    categories: List[str],
    ticket_id: str,
    owner: str,
    ticket_type: str = "",
) -> list[dict]:
    """Validate, upload and record each file; returns TicketFile dicts."""
    files = [f for f in files if f.filename]
    if len(files) > MAX_FILES:
        raise HTTPException(status_code=413, detail=f"Envie até {MAX_FILES} arquivos por vez.")
    blobs = []
    for f in files:
        ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
        if ext not in MIME_TYPES:
            raise HTTPException(status_code=415, detail="Use arquivos PDF, JPG, PNG, DOCX ou XLSX.")
        data = await f.read()
        if len(data) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail=f"O arquivo {f.filename} passa de 10 MB.")
        blobs.append((f.filename, ext, data))
    out = []
    for i, (name, ext, data) in enumerate(blobs):
        path = f"{APP_NAME}/tickets/{ticket_id}/{uuid.uuid4()}.{ext}"
        try:
            result = await run_in_threadpool(put_object, path, data, MIME_TYPES[ext])
        except (requests.RequestException, RuntimeError):
            raise HTTPException(status_code=503, detail="Não foi possível guardar os anexos agora. Tente novamente em instantes.")
        file_id = str(uuid.uuid4())
        label = labels[i].strip()[:120] if i < len(labels) else ""
        raw_category = categories[i] if i < len(categories) else ""
        category = normalize_category(raw_category) if (raw_category or "").strip() else guess_category(label, ticket_type)
        await db.ticket_files.insert_one({
            "id": file_id, "ticket_id": ticket_id, "storage_path": result["path"], "name": name[:200],
            "label": label, "category": category, "content_type": MIME_TYPES[ext], "size": len(data),
            "uploaded_by": owner, "is_deleted": False, "created_at": datetime.now(timezone.utc),
        })
        out.append({"id": file_id, "name": name[:200], "label": label, "category": category, "size": len(data)})
    return out


async def _next_protocol() -> str:
    doc = await db.counters.find_one_and_update(
        {"_id": "ticket_protocol"}, {"$inc": {"seq": 1}}, upsert=True, return_document=ReturnDocument.AFTER
    )
    return f"WR-{doc['seq']:04d}"


# ---- Documentos (guias "Documentos" e "Folhas e encargos") ----

async def _documents(client_id: str | None = None) -> dict:
    query = {"client_id": client_id} if client_id else {}
    tickets = await db.tickets.find(
        query, {"_id": 0, "id": 1, "protocol": 1, "type": 1, "client_name": 1}
    ).to_list(5000)
    by_id = {t["id"]: t for t in tickets}
    files = await db.ticket_files.find({"is_deleted": False}, NO_ID).sort("created_at", -1).to_list(5000)
    items = []
    for f in files:
        ticket = by_id.get(f.get("ticket_id"))
        if not ticket:
            continue
        category = (f.get("category") or "").strip() or guess_category(f.get("label", ""), ticket.get("type", ""))
        items.append({
            "id": f["id"],
            "name": f.get("name", ""),
            "label": f.get("label", ""),
            "category": normalize_category(category),
            "size": f.get("size", 0),
            "created_at": f.get("created_at"),
            "ticket_id": ticket["id"],
            "protocol": ticket.get("protocol", ""),
            "ticket_type": ticket.get("type", ""),
            "client_name": ticket.get("client_name", ""),
            "uploaded_by": "admin" if str(f.get("uploaded_by", "")).startswith("admin") else "client",
        })
    return {"categories": DOC_CATEGORIES, "payroll": PAYROLL_CATEGORIES, "items": items}


@router.get("/client/documents")
async def my_documents(client: dict = Depends(current_client)):
    """Todos os documentos dos chamados do cliente (base das guias Documentos e Folhas)."""
    return await _documents(client["id"])


@router.get("/admin/documents")
async def all_documents(_: str = Depends(current_admin)):
    return await _documents()


# ---- Client ----

@router.get("/client/tickets", response_model=List[Ticket])
async def my_tickets(client: dict = Depends(current_client)):
    docs = await db.tickets.find({"client_id": client["id"]}, NO_ID).sort("created_at", -1).to_list(1000)
    return [Ticket(**_aware(d)) for d in docs]


@router.post("/client/tickets", response_model=Ticket, status_code=201)
async def create_ticket(
    request: Request,
    background: BackgroundTasks,
    data: str = Form(...),
    files: List[UploadFile] = File(default=[]),
    client: dict = Depends(current_client),
):
    body: TicketCreate = _parse(TicketCreate, data)
    ticket_id = str(uuid.uuid4())
    stored = await _store_files(files, body.labels, body.categories, ticket_id, "client:" + client["id"], body.type)
    now = datetime.now(timezone.utc)
    company = body.company.strip()
    doc = {
        "id": ticket_id, "protocol": await _next_protocol(), "client_id": client["id"], "client_name": client["name"],
        "type": body.type, "cnpj": body.cnpj.strip(), "company": company, "owner": body.owner.strip(),
        "collaborator": body.collaborator.strip(),
        "title": f"{body.type} · {company}",
        "fields": [[str(p[0])[:120], str(p[1])[:300]] for p in body.fields if len(p) == 2],
        "description": body.description.strip() or ("Solicitação inicial de aviso prévio." if body.request_first else ""),
        "request_first": body.request_first, "supplement": "", "status": "Aberto", "response": "",
        "client_files": stored, "files": [], "created_at": now, "updated_at": now,
    }
    await db.tickets.insert_one(doc.copy())
    background.add_task(notify_office_new_ticket, public_base(request), doc, "new")
    return Ticket(**doc)


@router.post("/client/tickets/{id}/supplement", response_model=Ticket)
async def supplement_ticket(
    id: str,
    request: Request,
    background: BackgroundTasks,
    data: str = Form(...),
    files: List[UploadFile] = File(default=[]),
    client: dict = Depends(current_client),
):
    body: TicketSupplement = _parse(TicketSupplement, data)
    ticket = await db.tickets.find_one({"id": id, "client_id": client["id"]}, NO_ID)
    if not ticket:
        raise HTTPException(status_code=404, detail="Chamado não encontrado")
    if not ticket.get("request_first") or ticket.get("supplement"):
        raise HTTPException(status_code=409, detail="Este chamado já foi complementado.")
    stored = await _store_files(files, body.labels, body.categories, id, "client:" + client["id"], ticket.get("type", ""))
    doc = await db.tickets.find_one_and_update(
        {"id": id, "client_id": client["id"]},
        {"$set": {"supplement": body.supplement.strip(), "status": "Em atendimento", "updated_at": datetime.now(timezone.utc)},
         "$push": {"client_files": {"$each": stored}}},
        projection=NO_ID, return_document=ReturnDocument.AFTER,
    )
    doc = _aware(doc)
    background.add_task(notify_office_new_ticket, public_base(request), doc, "supplement")
    return Ticket(**doc)


# ---- Admin ----

@router.get("/admin/tickets", response_model=List[Ticket])
async def all_tickets(_: str = Depends(current_admin)):
    docs = await db.tickets.find({}, NO_ID).sort("created_at", -1).to_list(5000)
    return [Ticket(**_aware(d)) for d in docs]


@router.patch("/admin/tickets/{id}", response_model=Ticket)
async def answer_ticket(
    id: str,
    request: Request,
    background: BackgroundTasks,
    data: str = Form(...),
    files: List[UploadFile] = File(default=[]),
    admin: str = Depends(current_admin),
):
    body: TicketAdminUpdate = _parse(TicketAdminUpdate, data)
    before = await db.tickets.find_one({"id": id}, NO_ID)
    if not before:
        raise HTTPException(status_code=404, detail="Chamado não encontrado")
    stored = await _store_files(files, [], body.categories, id, "admin:" + admin, before.get("type", ""))
    doc = await db.tickets.find_one_and_update(
        {"id": id},
        {"$set": {"status": body.status, "response": body.response.strip(), "updated_at": datetime.now(timezone.utc)},
         "$push": {"files": {"$each": stored}}},
        projection=NO_ID, return_document=ReturnDocument.AFTER,
    )
    doc = _aware(doc)
    changed = stored or before["status"] != doc["status"] or before.get("response", "") != doc["response"]
    if changed:
        client = await db.clients.find_one({"id": doc["client_id"]}, {"_id": 0, "email": 1})
        background.add_task(notify_client_update, public_base(request), doc, (client or {}).get("email") or None)
    return Ticket(**doc)


# ---- Download (admin, or the client who owns the ticket) ----

@router.get("/tickets/files/{file_id}")
async def download_file(file_id: str, request: Request):
    record = await db.ticket_files.find_one({"id": file_id, "is_deleted": False}, NO_ID)
    if not record:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado")
    allowed = False
    try:
        read_session(request, ADMIN_COOKIE, "admin")
        allowed = True
    except HTTPException:
        try:
            client = await current_client(request)
            allowed = await db.tickets.find_one({"id": record["ticket_id"], "client_id": client["id"]}, {"_id": 1}) is not None
        except HTTPException:
            allowed = False
    if not allowed:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado")
    try:
        data, _ = await run_in_threadpool(get_object, record["storage_path"])
    except (requests.RequestException, RuntimeError):
        raise HTTPException(status_code=503, detail="Arquivo indisponível no momento. Tente novamente.")
    return Response(
        content=data,
        media_type=record["content_type"],
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(record['name'])}", "Cache-Control": "private, max-age=3600"},
    )
