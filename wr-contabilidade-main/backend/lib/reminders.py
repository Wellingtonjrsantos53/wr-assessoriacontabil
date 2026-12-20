"""Lembretes automáticos de boleto no WhatsApp, alguns dias antes do vencimento.

Roda uma vez por dia dentro do próprio app (sem serviço externo) e nunca manda
o mesmo lembrete duas vezes para a mesma fatura.
"""

import logging
import os
from datetime import date, datetime, timedelta, timezone

from lib.db import db
from lib.dates import today_iso
from lib.whatsapp import is_configured, send_whatsapp

logger = logging.getLogger(__name__)

NO_ID = {"_id": 0}
TZ = "America/Fortaleza"  # Parnaíba-PI / Brejo-MA


def days_before() -> int:
    try:
        return max(1, min(30, int(os.environ.get("INVOICE_REMINDER_DAYS") or 5)))
    except ValueError:
        return 5


def _br(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d/%m/%Y")
    except ValueError:
        return iso or "—"


def build_message(client_name: str, invoice: dict, base: str) -> str:
    ref = invoice.get("reference") or "sua fatura"
    due = _br(invoice.get("due_date", ""))
    desc = invoice.get("description") or ""
    lines = [
        f"Olá, {client_name}! Aqui é a WR Contabilidade.",
        f"Lembrete: o boleto de {ref}{' (' + desc + ')' if desc else ''} vence em {due}.",
        "Para baixar o boleto e informar o pagamento, entre na Área do cliente:",
        f"{base}/cliente/login",
        "Se já pagou, pode ignorar esta mensagem. Qualquer dúvida, estamos à disposição.",
    ]
    return "\n".join(lines)


async def run_due_reminders(base: str = "", days: int | None = None) -> dict:
    """Envia os lembretes das faturas que vencem em `days` dias."""
    ahead = days if days is not None else days_before()
    today = date.fromisoformat(today_iso(TZ))
    target = (today + timedelta(days=ahead)).isoformat()
    result = {"date": target, "checked": 0, "sent": 0, "failed": 0, "skipped": 0, "details": []}

    if not is_configured():
        result["skipped"] = -1
        result["details"].append("WhatsApp não configurado (WHATSAPP_TOKEN / WHATSAPP_PHONE_NUMBER_ID)")
        logger.info("lembretes de boleto: WhatsApp não configurado, nada enviado")
        return result

    docs = await db.invoices.find({"status": "Pendente", "due_date": target}, NO_ID).to_list(2000)
    result["checked"] = len(docs)
    now = datetime.now(timezone.utc)
    for doc in docs:
        if doc.get("reminder_for") == target:
            result["skipped"] += 1
            continue
        client = await db.clients.find_one(
            {"id": doc.get("client_id", "")}, {"_id": 0, "name": 1, "phone": 1}
        ) or {}
        name = client.get("name") or doc.get("client_name") or "cliente"
        ok, detail = send_whatsapp(client.get("phone"), build_message(name, doc, base))
        await db.invoice_reminders.insert_one({
            "id": f"{doc['id']}:{target}",
            "invoice_id": doc["id"],
            "client_id": doc.get("client_id", ""),
            "due_date": target,
            "phone": client.get("phone", ""),
            "sent": ok,
            "detail": detail,
            "created_at": now,
        })
        if ok:
            result["sent"] += 1
            await db.invoices.update_one(
                {"id": doc["id"]},
                {"$set": {
                    "reminder_sent_at": now,
                    "reminder_for": target,
                    "reminder_status": "enviado",
                    "updated_at": now,
                }},
            )
        else:
            result["failed"] += 1
            await db.invoices.update_one(
                {"id": doc["id"]},
                {"$set": {"reminder_status": "falhou", "reminder_detail": detail, "updated_at": now}},
            )
        result["details"].append(f"{name}: {detail}")
    logger.info(
        "lembretes de boleto para %s: %s enviado(s), %s falha(s), %s já enviado(s)",
        target, result["sent"], result["failed"], result["skipped"],
    )
    return result


async def reminder_loop() -> None:
    """Roda de 6 em 6 horas enquanto o app estiver no ar."""
    import asyncio

    from lib.notify import public_base_from_env

    await asyncio.sleep(90)  # deixa o app terminar de subir
    while True:
        try:
            await run_due_reminders(public_base_from_env())
        except Exception as exc:  # noqa: BLE001 - nunca derruba o app
            logger.warning("lembretes de boleto falharam: %s", exc)
        await asyncio.sleep(6 * 3600)
