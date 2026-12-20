"""Public contact form (+ admin inbox) and published site content (galeria, serviços, temas, redes)."""

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request

from lib.content_store import read_content, write_content
from lib.db import db
from lib.notify import notify_office_contact, public_base
from models.contact import ContactCreate, ContactMessage, SiteContent
from routers.auth import current_admin

router = APIRouter()

CONTACT_LIMIT = 3  # messages per IP per 10 minutes
MAX_CONTENT_BYTES = 12 * 1024 * 1024


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "")


def _aware(doc: dict) -> dict:
    for k in ("created_at", "updated_at"):
        if doc.get(k) and doc[k].tzinfo is None:
            doc[k] = doc[k].replace(tzinfo=timezone.utc)
    return doc


@router.post("/contact", response_model=ContactMessage, status_code=201)
async def send_contact(body: ContactCreate, request: Request, background: BackgroundTasks):
    ip = _client_ip(request)
    since = datetime.now(timezone.utc) - timedelta(minutes=10)
    if await db.contacts.count_documents({"ip": ip, "created_at": {"$gte": since}}) >= CONTACT_LIMIT:
        raise HTTPException(status_code=429, detail="Você já enviou mensagens recentemente. Aguarde alguns minutos.")
    if "@" not in body.email:
        raise HTTPException(status_code=422, detail="Informe um e-mail válido.")
    address = ", ".join(p for p in [
        " ".join(p for p in [body.logradouro, body.numero] if p), body.bairro,
        " - ".join(p for p in [body.cidade, body.uf] if p), body.cep] if p)
    doc = {
        "id": str(uuid.uuid4()), "cnpj": body.cnpj, "empresa": body.empresa.strip(), "email": body.email.strip(),
        "telefone": body.telefone, "regime": body.regime, "colaboradores": body.colaboradores, "servico": body.servico,
        "mensagem": body.mensagem.strip(), "endereco": address, "read": False, "ip": ip,
        "created_at": datetime.now(timezone.utc),
    }
    await db.contacts.insert_one(doc.copy())
    background.add_task(notify_office_contact, public_base(request), doc)
    return ContactMessage(**doc)


@router.get("/admin/contacts", response_model=List[ContactMessage])
async def list_contacts(_: str = Depends(current_admin)):
    docs = await db.contacts.find({}, {"_id": 0, "ip": 0}).sort("created_at", -1).to_list(2000)
    return [ContactMessage(**_aware(d)) for d in docs]


@router.patch("/admin/contacts/{id}/read", response_model=ContactMessage)
async def mark_contact_read(id: str, _: str = Depends(current_admin)):
    doc = await db.contacts.find_one_and_update({"id": id}, {"$set": {"read": True}}, projection={"_id": 0, "ip": 0},
                                                return_document=True)
    if not doc:
        raise HTTPException(status_code=404, detail="Mensagem não encontrada")
    return ContactMessage(**_aware(doc))


@router.get("/site/content", response_model=SiteContent)
async def get_site_content():
    content, updated_at = await read_content()
    return SiteContent(content=content, updated_at=updated_at)


@router.put("/admin/site/content", response_model=SiteContent)
async def publish_site_content(request: Request, _: str = Depends(current_admin)):
    raw = await request.body()
    if len(raw) > MAX_CONTENT_BYTES:
        raise HTTPException(status_code=413, detail="O conteúdo ficou grande demais. Use imagens menores.")
    try:
        content = json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=422, detail="Conteúdo inválido")
    allowed = {"services", "gallery", "themes", "reviews", "social"}
    if not isinstance(content, dict) or not set(content) <= allowed:
        raise HTTPException(status_code=422, detail="Conteúdo inválido")
    now = await write_content(content)
    return SiteContent(content=content, updated_at=now)
