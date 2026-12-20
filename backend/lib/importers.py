"""Parsers for the payroll-system exports: Dados trabalhador (.xlsx), Controle de Férias and Exames SST (.pdf).
Only the fields the Área do cliente uses are kept (data minimisation)."""

import io
import re
import shutil
import subprocess
import tempfile

import openpyxl

DATE = r"\d{2}/\d{2}/\d{4}"
CNPJ_RE = re.compile(r"CNPJ:\s*([\d./-]{14,18})")
XLSX_FIELDS = {
    "Matrícula": "matricula", "Nome": "nome", "CPF": "cpf", "Data de nascimento": "nascimento",
    "Cargo": "cargo", "Data de admissão": "admissao", "Número de telefone": "telefone",
}
FERIAS_ROW = re.compile(rf"({DATE})\s+a\s+({DATE})\s+(\d{{1,2}}/12)\s+({DATE})\s+(E\s*-\s*[PAV]|PD|[PAVS])\s*$")
EXAME_ROW = re.compile(rf"^\s*(\d+)\s+(.+?)\s{{2,}}({DATE})\s+({DATE})\s+([A-ZÀ-Ú ]+?)\s*$")


def iso(d: str) -> str:
    d = (d or "").strip()
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", d)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""


def pdf_text(data: bytes) -> str:
    """Layout-preserving text: poppler's pdftotext, falling back to pypdf's layout mode."""
    if shutil.which("pdftotext"):
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(data)
            f.flush()
            out = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, timeout=30)
            if out.returncode == 0:
                return out.stdout.decode("utf-8", "replace")
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    return "\n".join(p.extract_text(extraction_mode="layout") or "" for p in reader.pages)


def _header(text: str) -> tuple[str, str]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    company = ""
    for i, ln in enumerate(lines[:8]):
        if ln.startswith(("Controle de Férias", "Exames Ocupacionais")) and i + 1 < len(lines):
            company = re.sub(r"\s{2,}.*$", "", lines[i + 1]).strip()
            break
    m = CNPJ_RE.search(text.replace("\n", " "))
    return company, (m.group(1) if m else "")


def parse_xlsx(data: bytes) -> list[dict]:
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)
    header = [str(h or "").strip() for h in next(rows, [])]
    idx = {XLSX_FIELDS[h]: i for i, h in enumerate(header) if h in XLSX_FIELDS}
    if "matricula" not in idx or "nome" not in idx:
        raise ValueError("A planilha não tem as colunas Matrícula e Nome.")
    out = []
    for r in rows:
        rec = {k: ("" if i >= len(r) or r[i] is None else str(r[i]).strip()) for k, i in idx.items()}
        if not rec.get("matricula") or not rec.get("nome"):
            continue
        rec["nascimento"] = iso(rec.get("nascimento", ""))
        rec["admissao"] = iso(rec.get("admissao", ""))
        out.append(rec)
    return out


def parse_ferias(text: str) -> dict[str, dict]:
    """{matricula: {"nome", "admissao", "ferias": [...]}} from the 'Controle de Férias' report."""
    result: dict[str, dict] = {}
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        m = FERIAS_ROW.search(ln)
        if not m:
            continue
        head = re.match(rf"^\s*(\d+)\s+(.*?)\s*({DATE})", ln)
        if not head:
            continue
        mat = head.group(1)
        name = head.group(2).strip()
        # names wrap onto the line above/below in the layout output
        above = lines[i - 1].strip() if i > 0 else ""
        below = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if not name:
            name = " ".join(p for p in [above if above and not re.search(r"\d", above) else "",
                                         below if below and not re.search(r"\d", below) else ""] if p)
        middle = ln[head.end():m.start()].strip()
        ultimas = "Sem férias registradas" if "não possui Férias" in middle else re.sub(r"\s{2,}", " · ", middle)
        rec = result.setdefault(mat, {"nome": name, "admissao": iso(head.group(3)), "ferias": []})
        rec["ferias"].append({
            "aquisitivo_inicio": iso(m.group(1)), "aquisitivo_fim": iso(m.group(2)), "avos": m.group(3),
            "data_limite": iso(m.group(4)), "status": re.sub(r"\s+", " ", m.group(5)), "ultimas_ferias": ultimas,
        })
    return result


def parse_exames(text: str) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for ln in text.splitlines():
        m = EXAME_ROW.match(ln)
        if m:
            rec = result.setdefault(m.group(1), {"nome": m.group(2).strip(), "exames": []})
            rec["exames"].append({"ultimo": iso(m.group(3)), "vencimento": iso(m.group(4)), "tipo": m.group(5).strip()})
    return result


def detect_pdf(text: str) -> str:
    head = text[:600]
    if "Controle de Férias" in head:
        return "ferias"
    if "Exames Ocupacionais" in head:
        return "exames"
    return "desconhecido"


header = _header
