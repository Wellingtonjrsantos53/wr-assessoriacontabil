"""Envio de mensagens pelo WhatsApp Cloud API (Meta).

Precisa de duas variáveis de ambiente:
  WHATSAPP_TOKEN            token permanente do app da Meta
  WHATSAPP_PHONE_NUMBER_ID  id do número de telefone do WhatsApp Business

Sem essas variáveis nada é enviado: a função devolve (False, motivo) e o
sistema apenas registra no log — assim o app continua funcionando.
"""

import logging
import os
import re

import requests

logger = logging.getLogger(__name__)

API_VERSION = (os.environ.get("WHATSAPP_API_VERSION") or "v21.0").strip()
DEFAULT_COUNTRY = (os.environ.get("WHATSAPP_DEFAULT_COUNTRY") or "55").strip()  # Brasil


def _token() -> str:
    return (os.environ.get("WHATSAPP_TOKEN") or "").strip()


def _phone_id() -> str:
    return (os.environ.get("WHATSAPP_PHONE_NUMBER_ID") or "").strip()


def is_configured() -> bool:
    return bool(_token() and _phone_id())


def normalize_phone(raw: str | None) -> str:
    """Só dígitos, com DDI. Ex.: '(98) 98599-3433' -> '5598985993433'."""
    digits = re.sub(r"\D", "", raw or "")
    if not digits:
        return ""
    if len(digits) <= 11 and not digits.startswith(DEFAULT_COUNTRY):
        digits = DEFAULT_COUNTRY + digits
    return digits


def send_whatsapp(phone: str | None, message: str, template: str | None = None) -> tuple[bool, str]:
    """Envia um texto. Retorna (enviado, detalhe)."""
    if not is_configured():
        return False, "WhatsApp não configurado (WHATSAPP_TOKEN / WHATSAPP_PHONE_NUMBER_ID)"
    number = normalize_phone(phone)
    if len(number) < 12:
        return False, "Cliente sem telefone válido para WhatsApp"
    url = f"https://graph.facebook.com/{API_VERSION}/{_phone_id()}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": number,
        "type": "text",
        "text": {"preview_url": False, "body": message[:4096]},
    }
    try:
        response = requests.post(
            url,
            json=payload,
            headers={"Authorization": f"Bearer {_token()}", "Content-Type": "application/json"},
            timeout=20,
        )
    except requests.RequestException as exc:
        logger.warning("whatsapp: falha de rede ao enviar para %s: %s", number, exc)
        return False, "Falha de rede ao falar com o WhatsApp"
    if response.status_code >= 400:
        detail = response.text[:300]
        logger.warning("whatsapp: erro %s para %s: %s", response.status_code, number, detail)
        return False, f"WhatsApp respondeu {response.status_code}: {detail}"
    return True, "Mensagem enviada"
