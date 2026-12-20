"""Contas a receber (admin) e Financeiro (cliente).

O admin anexa o boleto e controla o status; o cliente baixa o boleto e informa
o pagamento — com comprovante ou apenas avisando que pagou.
"""

import uuid
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import quote

import requests
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from lib.db import db
from lib.notify import office_email, public_base, safe_send
from lib.security import read_session
from models.finance import (
    INVOICE_STATUSES,
    Invoice,
    InvoiceCreate,
    InvoiceFile,
    InvoicePayment,
    InvoiceStatusUpdate,
)
from routers.auth import COOKIE_NAME as ADMIN_COOKIE, current_admin
from routers.clients import current_client
from storage import APP_NAME, get_object, put_object

router = APIRouter()
NO_ID = {"_id": 0}
MAX_FILE_BYTES = 10 * 1024 * 1024
MIME_TYPES = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
}
ACCEPT = "PDF, JPG ou PNG"


def _parse(model, raw: str):
    try:
        return model.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False, include_context=False))


async def _save_file(file: UploadFile | None, invoice_id: str, client_id: str, kind: str) -> Optional[dict]:
    """Guarda o boleto ou o comprovante no Firebase Storage e registra em `invoice_files`."""
    if not file or not file.filename:
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in MIME_TYPES:
        raise HTTPException(status_code=415, detail=f"Use arquivos {ACCEPT}.")
    data = await file.read()
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail=f"O arquivo {file.filename} passa de 10 MB.")
    path = f"{APP_NAME}/invoices/{invoice_id}/{kind}-{uuid.uuid4()}.{ext}"
    try:
        result = await run_in_threadpool(put_object, path, data, MIME_TYPES[ext])
    except (requests.RequestException, RuntimeError):
        raise HTTPException(status_code=503, detail="Não foi possível guardar o arquivo agora. Tente novamente em instantes.")
    record = {
        "id": str(uuid.uuid4()),
        "invoice_id": invoice_id,
        "client_id": client_id,
        "kind": kind,
        "name": file.filename[:200],
        "content_type": MIME_TYPES[ext],
        "size": len(data),
        "storage_path": result["path"],
        "created_at": datetime.now(timezone.utc),
    }
    await db.invoice_files.insert_one(record.copy())
    return {
        "id": record["id"],
        "name": record["name"],
        "content_type": record["content_type"],
        "size": record["size"],
        "storage_path": record["storage_path"],
    }


def _out(doc: dict) -> Invoice:
    return Invoice(**{k: v for k, v in doc.items() if k != "_id"})


def _history(doc: dict) -> list[dict]:
    return list(doc.get("history") or [])


async def _client_name(client_id: str) -> str:
    doc = await db.clients.find_one({"id": client_id}, {"_id": 0, "name": 1})
    return (doc or {}).get("name", "")


async def _notify_office(request: Request, doc: dict, note: str) -> None:
    """Avisa o escritório por e-mail quando o cliente informa um pagamento."""
    base = public_base(request)
    html = (
        '<div style="font-family:Arial,sans-serif;color:#163330">'
        f"<h2 style='color:#103b39'>Pagamento informado</h2>"
        f"<p>O cliente <strong>{doc.get('client_name', '')}</strong> informou o pagamento"
        f" da fatura <strong>{doc.get('reference') or 'sem competência'}</strong>"
        f" (vencimento {doc.get('due_date') or '—'}).</p>"
        f"<p>Observação: {note or 'sem observação'}</p>"
        f"<p>Comprovante: {'enviado' if doc.get('receipt') else 'não enviado'}</p>"
        f'<p><a href="{base}/wr/index.html?admin=1">Abrir Contas a Receber</a></p></div>'
    )
    await safe_send(office_email(), "Pagamento informado por cliente", html, f"invoice-{doc['id']}")


# ---- Contas a receber (admin) ----

@router.get("/admin/invoices", response_model=List[Invoice])
async def list_invoices(client_id: str = "", _: str = Depends(current_admin)):
    query = {"client_id": client_id} if client_id else {}
    docs = await db.invoices.find(query, NO_ID).sort("created_at", -1).to_list(2000)
    return [_out(d) for d in docs]


@router.post("/admin/invoices", response_model=Invoice, status_code=201)
async def create_invoice(
    data: str = Form(...),
    boleto: UploadFile = File(default=None),
    _: str = Depends(current_admin),
):
    body: InvoiceCreate = _parse(InvoiceCreate, data)
    if not await db.clients.find_one({"id": body.client_id}, {"_id": 1}):
        raise HTTPException(status_code=404, detail="Cliente não encontrado")
    invoice_id = str(uuid.uuid4())
    stored = await _save_file(boleto, invoice_id, body.client_id, "boleto")
    now = datetime.now(timezone.utc)
    doc = {
        "id": invoice_id,
        "client_id": body.client_id,
        "client_name": await _client_name(body.client_id),
        "reference": body.reference.strip(),
        "description": body.description.strip(),
        "due_date": body.due_date.strip(),
        "status": body.status if body.status in INVOICE_STATUSES else "Pendente",
        "boleto": stored,
        "payment_note": "",
        "payment_informed_at": None,
        "receipt": None,
        "history": [{"at": now, "status": body.status, "by": "admin", "note": "Fatura cadastrada"}],
        "created_at": now,
        "updated_at": now,
    }
    await db.invoices.insert_one(doc.copy())
    return _out(doc)


@router.patch("/admin/invoices/{invoice_id}", response_model=Invoice)
async def update_invoice_status(invoice_id: str, body: InvoiceStatusUpdate, _: str = Depends(current_admin)):
    doc = await db.invoices.find_one({"id": invoice_id}, NO_ID)
    if not doc:
        raise HTTPException(status_code=404, detail="Fatura não encontrada")
    now = datetime.now(timezone.utc)
    history = _history(doc)
    history.append({"at": now, "status": body.status, "by": "admin", "note": body.note.strip()})
    await db.invoices.update_one(
        {"id": invoice_id},
        {"$set": {"status": body.status, "history": history, "updated_at": now}},
    )
    doc.update({"status": body.status, "history": history, "updated_at": now})
    return _out(doc)


@router.post("/admin/invoices/{invoice_id}/boleto", response_model=Invoice)
async def replace_boleto(invoice_id: str, boleto: UploadFile = File(...), _: str = Depends(current_admin)):
    doc = await db.invoices.find_one({"id": invoice_id}, NO_ID)
    if not doc:
        raise HTTPException(status_code=404, detail="Fatura não encontrada")
    stored = await _save_file(boleto, invoice_id, doc["client_id"], "boleto")
    now = datetime.now(timezone.utc)
    await db.invoices.update_one({"id": invoice_id}, {"$set": {"boleto": stored, "updated_at": now}})
    doc.update({"boleto": stored, "updated_at": now})
    return _out(doc)


@router.delete("/admin/invoices/{invoice_id}")
async def delete_invoice(invoice_id: str, _: str = Depends(current_admin)):
    doc = await db.invoices.find_one({"id": invoice_id}, {"_id": 0, "id": 1})
    if not doc:
        raise HTTPException(status_code=404, detail="Fatura não encontrada")
    await db.invoices.delete_many({"id": invoice_id})
    return {"ok": True}


@router.post("/admin/invoices/reminders/run")
async def run_reminders_now(request: Request, days: int = 0, _: str = Depends(current_admin)):
    """Dispara agora os lembretes de vencimento (por padrão, 5 dias antes)."""
    from lib.notify import public_base
    from lib.reminders import days_before, run_due_reminders
    from lib.whatsapp import is_configured

    result = await run_due_reminders(public_base(request), days or days_before())
    result["whatsapp_configured"] = is_configured()
    return result


@router.get("/admin/invoices/reminders/status")
async def reminders_status(_: str = Depends(current_admin)):
    from lib.reminders import days_before
    from lib.whatsapp import is_configured

    return {"configured": is_configured(), "days_before": days_before()}


# ---- Financeiro (cliente) ----

@router.get("/client/invoices", response_model=List[Invoice])
async def my_invoices(client: dict = Depends(current_client)):
    docs = await db.invoices.find({"client_id": client["id"]}, NO_ID).sort("created_at", -1).to_list(1000)
    return [_out(d) for d in docs]


@router.post("/client/invoices/{invoice_id}/payment", response_model=Invoice)
async def inform_payment(
    invoice_id: str,
    request: Request,
    data: str = Form(default="{}"),
    receipt: UploadFile = File(default=None),
    client: dict = Depends(current_client),
):
    doc = await db.invoices.find_one({"id": invoice_id, "client_id": client["id"]}, NO_ID)
    if not doc:
        raise HTTPException(status_code=404, detail="Fatura não encontrada")
    body: InvoicePayment = _parse(InvoicePayment, data)
    stored = await _save_file(receipt, invoice_id, client["id"], "comprovante")
    now = datetime.now(timezone.utc)
    history = _history(doc)
    history.append({"at": now, "status": "Em análise", "by": "client", "note": body.note.strip() or "Pagamento informado pelo cliente"})
    changes = {
        "status": "Em análise",
        "payment_note": body.note.strip(),
        "payment_informed_at": now,
        "history": history,
        "updated_at": now,
    }
    if stored:
        changes["receipt"] = stored
    await db.invoices.update_one({"id": invoice_id}, {"$set": changes})
    doc.update(changes)
    await _notify_office(request, doc, body.note.strip())
    return _out(doc)


# ---- Download (admin, ou o cliente dono da fatura) ----

@router.get("/invoices/files/{file_id}")
async def download_invoice_file(file_id: str, request: Request):
    record = await db.invoice_files.find_one({"id": file_id}, NO_ID)
    if not record:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado")
    allowed = False
    try:
        read_session(request, ADMIN_COOKIE, "admin")
        allowed = True
    except HTTPException:
        try:
            client = await current_client(request)
            allowed = record.get("client_id") == client["id"]
        except HTTPException:
            allowed = False
    if not allowed:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado")
    try:
        content, _ = await run_in_threadpool(get_object, record["storage_path"])
    except (requests.RequestException, RuntimeError):
        raise HTTPException(status_code=503, detail="Arquivo indisponível no momento. Tente novamente.")
    return Response(
        content=content,
        media_type=record.get("content_type", "application/octet-stream"),
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(record['name'])}",
            "Cache-Control": "private, max-age=3600",
        },
    )
