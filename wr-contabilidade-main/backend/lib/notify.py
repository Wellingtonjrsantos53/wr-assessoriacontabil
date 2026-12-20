"""Server-side email templates for WR notifications. Recipients come from env/DB records only (G4)."""

import logging
import os
from html import escape

from fastapi import Request

from emailer import EMAIL_FROM_NAME, send_email

logger = logging.getLogger(__name__)


def office_email() -> str | None:
    return (os.environ.get("OFFICE_EMAIL") or "").strip() or None


def public_base(request: Request) -> str:
    """https origin of this app, taken from the incoming request (ingress sets x-forwarded-host)."""
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    return "https://" + host.split(",")[0].strip()


def public_base_from_env() -> str:
    """Origem pública para uso fora de uma requisição (rotinas automáticas)."""
    configured = (os.environ.get("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    if configured:
        return configured
    return "https://wrcontabilidade.shardweb.app"


def _layout(title: str, rows: list[tuple[str, str]], intro: str, link: str, link_label: str) -> str:
    cells = "".join(
        f'<tr><td style="padding:4px 0;color:#506762;font-size:13px;width:150px;vertical-align:top">{escape(k)}</td>'
        f'<td style="padding:4px 0;color:#163330;font-size:14px;white-space:pre-wrap">{escape(v)}</td></tr>'
        for k, v in rows if v
    )
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f6f5f0;padding:24px 0">'
        '<tr><td align="center"><table role="presentation" width="560" cellpadding="0" cellspacing="0" '
        'style="background:#ffffff;border:1px solid #dce3dd;border-radius:12px;font-family:Arial,sans-serif">'
        '<tr><td style="background:#103b39;padding:18px 24px;border-radius:12px 12px 0 0;border-bottom:3px solid #e2b75f">'
        f'<span style="color:#e2b75f;font-weight:bold;font-size:13px;letter-spacing:2px">WR CONTABILIDADE</span>'
        f'<div style="color:#ffffff;font-size:20px;font-weight:bold;margin-top:4px">{escape(title)}</div></td></tr>'
        f'<tr><td style="padding:22px 24px"><p style="color:#163330;font-size:15px;margin:0 0 14px">{escape(intro)}</p>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{cells}</table>'
        f'<p style="margin:22px 0 4px"><a href="{escape(link)}" style="background:#e2b75f;color:#092b29;padding:11px 18px;'
        f'border-radius:8px;text-decoration:none;font-weight:bold;font-size:14px">{escape(link_label)}</a></p></td></tr>'
        f'<tr><td style="padding:14px 24px;border-top:1px solid #dce3dd;color:#7a8c88;font-size:12px">'
        f'Enviado por {escape(EMAIL_FROM_NAME)} · Parnaíba-PI, Brejo-MA e região. Nunca pedimos sua senha por e-mail.</td></tr>'
        '</table></td></tr></table>'
    )


async def safe_send(to: str | None, subject: str, html: str, key: str) -> None:
    """Email is a side effect: a failure is logged, never breaks the user's request."""
    if not to:
        return
    try:
        await send_email(to=[to], subject=subject, html=html, idempotency_key=key)
    except Exception as exc:  # noqa: BLE001 - logged for the owner
        logger.warning("notification %s not sent: %s", key, exc)


async def notify_office_new_ticket(base: str, t: dict, event: str) -> None:
    title = "Novo chamado recebido" if event == "new" else "Chamado complementado"
    intro = (f"O cliente {t['client_name']} abriu um novo chamado." if event == "new"
             else f"O cliente {t['client_name']} enviou informações complementares.")
    rows = [("Protocolo", t["protocol"]), ("Assunto", t["type"]), ("Empresa", t["company"]), ("CNPJ", t["cnpj"]),
            ("Descrição", t["description"] if event == "new" else t.get("supplement", "")),
            ("Anexos", str(len(t.get("client_files", []))))]
    html = _layout(title, rows, intro, f"{base}/wr/portal-admissional.html?visao=administrador", "Abrir gestão de chamados")
    await safe_send(office_email(), f"{title}: {t['protocol']}", html, f"ticket-{event}-{t['id']}-{t['updated_at'].timestamp()}")


async def notify_client_update(base: str, t: dict, client_email: str | None) -> None:
    rows = [("Protocolo", t["protocol"]), ("Assunto", t["type"]), ("Situação", t["status"]),
            ("Resposta da WR", t.get("response", "")), ("Documentos da WR", str(len(t.get("files", []))))]
    html = _layout("Seu chamado foi atualizado", rows, f"Olá, {t['client_name']}. A equipe da WR atualizou seu chamado.",
                   f"{base}/wr/portal-admissional.html", "Ver na Área do cliente")
    await safe_send(client_email, f"Chamado {t['protocol']} atualizado: {t['status']}", html,
                    f"ticket-update-{t['id']}-{t['updated_at'].timestamp()}")


async def notify_office_contact(base: str, c: dict) -> None:
    rows = [("Empresa", c["empresa"]), ("CNPJ", c["cnpj"]), ("E-mail", c["email"]), ("Telefone", c["telefone"]),
            ("Regime", c["regime"]), ("Colaboradores", c["colaboradores"]), ("Serviço", c["servico"]),
            ("Endereço", c["endereco"]), ("Mensagem", c["mensagem"])]
    html = _layout("Nova mensagem pelo site", rows, "Uma nova solicitação chegou pelo formulário de contato do site.",
                   f"{base}/wr/index.html?admin=1", "Abrir painel")
    await safe_send(office_email(), f"Nova mensagem pelo site: {c['empresa']}", html, f"contact-{c['id']}")
