"""Envio de e-mail por API HTTP (Resend ou Brevo), sem depender da Emergent.

Basta definir RESEND_API_KEY ou BREVO_API_KEY nas variáveis de ambiente do app.
Sem chave configurada, as notificações são apenas registradas no log — o site e o
painel continuam funcionando normalmente.
"""

import logging
import os

import httpx
from fastapi import HTTPException

from email_guard import _assert_safe_email

logger = logging.getLogger(__name__)

EMAIL_FROM_NAME = "WR Contabilidade"
EMAIL_REPLY_TO = (os.environ.get("OFFICE_EMAIL") or "").strip() or None
RESEND_KEY = (os.environ.get("RESEND_API_KEY") or "").strip()
BREVO_KEY = (os.environ.get("BREVO_API_KEY") or "").strip()
EMAIL_FROM = (os.environ.get("EMAIL_FROM") or "").strip()


def _from_address() -> tuple[str, str]:
    raw = EMAIL_FROM
    if "<" in raw and raw.endswith(">"):
        name, address = raw.split("<", 1)
        return name.strip().strip('"') or EMAIL_FROM_NAME, address[:-1].strip()
    return EMAIL_FROM_NAME, raw


async def send_email(*, to: list[str], subject: str, html: str, idempotency_key: str | None = None) -> str:
    """Envia um e-mail; `html` vem sempre de template do servidor. Retorna o id do provedor."""
    _assert_safe_email(subject, html)
    name, address = _from_address()

    if RESEND_KEY:
        payload = {
            "from": f"{name} <{address}>" if address else f"{EMAIL_FROM_NAME} <onboarding@resend.dev>",
            "to": to,
            "subject": subject,
            "html": html,
        }
        if EMAIL_REPLY_TO:
            payload["reply_to"] = EMAIL_REPLY_TO
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {RESEND_KEY}"},
                json=payload,
            )
        if resp.status_code in (200, 201):
            return (resp.json() or {}).get("id", "")
        logger.warning("Resend recusou (%s): %s", resp.status_code, resp.text[:200])
        raise HTTPException(502, "Não foi possível enviar o e-mail")

    if BREVO_KEY:
        if not address:
            raise HTTPException(503, "Defina EMAIL_FROM com o remetente verificado no Brevo")
        payload = {
            "sender": {"name": name, "email": address},
            "to": [{"email": recipient} for recipient in to],
            "subject": subject,
            "htmlContent": html,
        }
        if EMAIL_REPLY_TO:
            payload["replyTo"] = {"email": EMAIL_REPLY_TO}
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={"api-key": BREVO_KEY, "content-type": "application/json"},
                json=payload,
            )
        if resp.status_code in (200, 201):
            return str((resp.json() or {}).get("messageId", ""))
        logger.warning("Brevo recusou (%s): %s", resp.status_code, resp.text[:200])
        raise HTTPException(502, "Não foi possível enviar o e-mail")

    raise HTTPException(503, "E-mail não configurado: defina RESEND_API_KEY ou BREVO_API_KEY")
