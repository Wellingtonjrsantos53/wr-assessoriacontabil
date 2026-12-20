"""Meus colaboradores: admin registers/imports per client; the client sees férias and exames."""

import uuid
from datetime import date, datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from lib import importers
from lib.dates import today_iso
from lib.db import db
from models.collaborators import Collaborator, CollaboratorInput, CollaboratorList, ImportedFile, ImportResult
from routers.auth import current_admin
from routers.clients import current_client

router = APIRouter()
NO_ID = {"_id": 0}
MAX_IMPORT_BYTES = 10 * 1024 * 1024
TZ = "America/Fortaleza"  # Parnaíba-PI / Brejo-MA


def _days(iso_date: str, today: date) -> int | None:
    try:
        return (date.fromisoformat(iso_date) - today).days
    except ValueError:
        return None


def _out(doc: dict, today: date, mask_cpf: bool = False) -> Collaborator:
    c = Collaborator(**doc)
    if mask_cpf and c.cpf:
        digits = "".join(ch for ch in c.cpf if ch.isdigit())
        c.cpf = f"***.{digits[3:6]}.{digits[6:9]}-**" if len(digits) == 11 else "***"
    dues = [e for e in c.exames if e.vencimento]
    if dues:
        c.exame_dias = _days(min(dues, key=lambda e: e.vencimento).vencimento, today)
    open_periods = sorted([f for f in c.ferias if f.status in ("V", "P", "A") and f.data_limite], key=lambda f: f.data_limite)
    current = next((f for f in open_periods if f.status in ("V", "P")), open_periods[0] if open_periods else None)
    if current:
        c.ferias_atual = current
        c.ferias_dias = _days(current.data_limite, today)
    return c


def _today() -> date:
    return date.fromisoformat(today_iso(TZ))


async def _list(client_id: str, mask: bool) -> CollaboratorList:
    today = _today()
    docs = await db.collaborators.find({"client_id": client_id}, NO_ID).sort("nome_lower", 1).to_list(2000)
    return CollaboratorList(today=today.isoformat(), items=[_out(d, today, mask) for d in docs])


async def _client_or_404(client_id: str) -> dict:
    client = await db.clients.find_one({"id": client_id}, {"_id": 0, "id": 1, "name": 1, "cnpj": 1})
    if not client:
        raise HTTPException(status_code=404, detail="Cliente não encontrado")
    return client


def _basic(body: CollaboratorInput) -> dict:
    data = body.model_dump(exclude={"exame", "ferias"})
    data = {k: v.strip() for k, v in data.items()}
    data["nome_lower"] = data["nome"].lower()
    return data


# ---- Client ----

@router.get("/client/collaborators", response_model=CollaboratorList)
async def my_collaborators(client: dict = Depends(current_client)):
    return await _list(client["id"], mask=True)


# ---- Admin ----

@router.get("/admin/clients/{client_id}/collaborators", response_model=CollaboratorList)
async def client_collaborators(client_id: str, _: str = Depends(current_admin)):
    await _client_or_404(client_id)
    return await _list(client_id, mask=False)


@router.post("/admin/clients/{client_id}/collaborators", response_model=Collaborator, status_code=201)
async def add_collaborator(client_id: str, body: CollaboratorInput, _: str = Depends(current_admin)):
    await _client_or_404(client_id)
    data = _basic(body)
    if await db.collaborators.find_one({"client_id": client_id, "matricula": data["matricula"]}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="Já existe um colaborador com esta matrícula para este cliente.")
    doc = {"id": str(uuid.uuid4()), "client_id": client_id, **data,
           "exames": [body.exame.model_dump()] if body.exame and body.exame.vencimento else [],
           "ferias": [body.ferias.model_dump()] if body.ferias and body.ferias.data_limite else [],
           "updated_at": datetime.now(timezone.utc)}
    await db.collaborators.insert_one(doc.copy())
    return _out(doc, _today())


@router.patch("/admin/collaborators/{id}", response_model=Collaborator)
async def edit_collaborator(id: str, body: CollaboratorInput, _: str = Depends(current_admin)):
    doc = await db.collaborators.find_one({"id": id}, NO_ID)
    if not doc:
        raise HTTPException(status_code=404, detail="Colaborador não encontrado")
    data = _basic(body)
    if data["matricula"] != doc["matricula"] and await db.collaborators.find_one(
            {"client_id": doc["client_id"], "matricula": data["matricula"]}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="Já existe um colaborador com esta matrícula para este cliente.")
    if body.exame is not None:
        exams = list(doc.get("exames", []))
        exams[:1] = [body.exame.model_dump()] if body.exame.vencimento else []
        data["exames"] = exams
    if body.ferias is not None:
        periods = list(doc.get("ferias", []))
        periods[:1] = [body.ferias.model_dump()] if body.ferias.data_limite else []
        data["ferias"] = periods
    data["updated_at"] = datetime.now(timezone.utc)
    await db.collaborators.update_one({"id": id}, {"$set": data})
    return _out({**doc, **data}, _today())


@router.delete("/admin/collaborators/{id}")
async def delete_collaborator(id: str, _: str = Depends(current_admin)):
    # Explicit admin action ("Excluir" + confirmation), filtered to one record by id.
    result = await db.collaborators.delete_one({"id": id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Colaborador não encontrado")
    return {"ok": True}


@router.post("/admin/clients/{client_id}/collaborators/import", response_model=ImportResult)
async def import_collaborators(client_id: str, files: List[UploadFile] = File(...), _: str = Depends(current_admin)):
    client = await _client_or_404(client_id)
    client_cnpj = "".join(ch for ch in client.get("cnpj", "") if ch.isdigit())
    report: list[ImportedFile] = []
    warnings: list[str] = []
    basics: dict[str, dict] = {}
    ferias: dict[str, dict] = {}
    exames: dict[str, dict] = {}
    for f in files:
        name = f.filename or "arquivo"
        data = await f.read()
        if len(data) > MAX_IMPORT_BYTES:
            raise HTTPException(status_code=413, detail=f"{name} passa de 10 MB.")
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        try:
            if ext == "xlsx":
                rows = importers.parse_xlsx(data)
                basics.update({r["matricula"]: r for r in rows})
                report.append(ImportedFile(name=name, kind="dados", rows=len(rows)))
                continue
            if ext != "pdf":
                raise ValueError("Formato não suportado (use .xlsx ou .pdf).")
            text = importers.pdf_text(data)
        except ValueError as exc:
            warnings.append(f"{name}: {exc}")
            report.append(ImportedFile(name=name, kind="desconhecido"))
            continue
        except Exception:  # noqa: BLE001 - corrupt or unreadable file
            warnings.append(f"{name}: não foi possível ler o arquivo.")
            report.append(ImportedFile(name=name, kind="desconhecido"))
            continue
        kind = importers.detect_pdf(text)
        company, cnpj = importers.header(text)
        if client_cnpj and cnpj and "".join(ch for ch in cnpj if ch.isdigit()) != client_cnpj:
            warnings.append(f"{name}: o CNPJ do relatório ({cnpj}) é diferente do CNPJ do cliente.")
        parsed = importers.parse_ferias(text) if kind == "ferias" else importers.parse_exames(text) if kind == "exames" else {}
        if kind == "desconhecido":
            warnings.append(f"{name}: relatório não reconhecido (esperado Controle de Férias ou Exames Ocupacionais).")
        (ferias if kind == "ferias" else exames).update(parsed) if parsed else None
        report.append(ImportedFile(name=name, kind=kind, company=company, cnpj=cnpj, rows=len(parsed)))

    created = updated = 0
    now = datetime.now(timezone.utc)
    for mat in sorted(set(basics) | set(ferias) | set(exames), key=lambda m: (len(m), m)):
        changes: dict = {"updated_at": now}
        if mat in basics:
            changes.update({k: v for k, v in basics[mat].items() if v})
        if mat in ferias:
            changes["ferias"] = ferias[mat]["ferias"]
        if mat in exames:
            changes["exames"] = exames[mat]["exames"]
        nome = (basics.get(mat) or ferias.get(mat) or exames.get(mat) or {}).get("nome", "")
        if nome:
            changes["nome_lower"] = nome.lower()
        existing = await db.collaborators.find_one({"client_id": client_id, "matricula": mat}, {"_id": 1})
        if existing:
            await db.collaborators.update_one({"client_id": client_id, "matricula": mat}, {"$set": changes})
            updated += 1
        else:
            doc = {"id": str(uuid.uuid4()), "client_id": client_id, "matricula": mat, "nome": nome, "cpf": "",
                   "nascimento": "", "cargo": "", "admissao": (ferias.get(mat) or {}).get("admissao", ""),
                   "telefone": "", "exames": [], "ferias": [], **changes}
            await db.collaborators.insert_one(doc)
            created += 1
    return ImportResult(files=report, created=created, updated=updated, warnings=warnings)
