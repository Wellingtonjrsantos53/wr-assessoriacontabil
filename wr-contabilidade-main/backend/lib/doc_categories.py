"""Categorias dos documentos anexados aos chamados.

A categoria alimenta as guias "Documentos" (tudo) e "Folhas e encargos"
(somente o que é de departamento pessoal / folha) na Área do cliente.
"""

DOC_CATEGORIES = [
    "Folha de pagamento",
    "FGTS",
    "DCTFWeb",
    "INSS / DARF",
    "eSocial",
    "IRRF",
    "13º salário",
    "Férias",
    "Aviso de Férias",
    "Aviso prévio",
    "Rescisão",
    "Advertência",
    "Atestados",
    "Cartão ponto",
    "Admissão",
    "Documentos pessoais",
    "Fiscal",
    "Contábil",
    "Outros",
]

# O que aparece na guia "Folhas e encargos".
PAYROLL_CATEGORIES = [
    "Folha de pagamento",
    "FGTS",
    "DCTFWeb",
    "INSS / DARF",
    "eSocial",
    "IRRF",
    "13º salário",
    "Férias",
    "Aviso de Férias",
    "Aviso prévio",
    "Rescisão",
    "Advertência",
    "Atestados",
    "Cartão ponto",
    "Admissão",
]

# Rótulo do documento no checklist -> categoria sugerida.
CATEGORY_BY_LABEL = {
    "Atestados": "Atestados",
    "Cartão ponto": "Cartão ponto",
    "Aviso de Férias": "Aviso de Férias",
    "Aviso prévio": "Aviso prévio",
    "Dados para o aviso": "Aviso prévio",
    "Relato da ocorrência": "Advertência",
    "Documento de apoio": "Advertência",
    "Notas fiscais": "Fiscal",
    "Relatório ou documento fiscal": "Fiscal",
    "Extratos ou demonstrativos": "Contábil",
    "Documentos contábeis de apoio": "Contábil",
    "RG ou CNH": "Documentos pessoais",
    "CPF": "Documentos pessoais",
    "CTPS Digital": "Documentos pessoais",
    "PIS/PASEP": "Documentos pessoais",
    "Comprovante de residência": "Documentos pessoais",
    "Certidão de nascimento ou casamento": "Documentos pessoais",
    "Título de eleitor": "Documentos pessoais",
    "Certificado de reservista": "Documentos pessoais",
    "Comprovante de escolaridade": "Documentos pessoais",
    "Dados bancários": "Documentos pessoais",
    "Certidão de nascimento e CPF dos dependentes": "Documentos pessoais",
    "Caderneta de vacinação dos dependentes": "Documentos pessoais",
    "Declaração escolar dos dependentes": "Documentos pessoais",
}

# Tipo do chamado -> categoria padrão quando o documento não tem rótulo conhecido.
CATEGORY_BY_TICKET = {
    "Folha de pagamento": "Folha de pagamento",
    "Férias": "Férias",
    "Aviso prévio": "Aviso prévio",
    "Desligamento": "Rescisão",
    "Advertência": "Advertência",
    "Contratação": "Admissão",
    "Fiscal": "Fiscal",
    "Contábil": "Contábil",
}


def normalize_category(value: str | None) -> str:
    """Garante uma categoria da lista (ou "Outros")."""
    text = (value or "").strip()
    return text if text in DOC_CATEGORIES else "Outros"


def guess_category(label: str | None, ticket_type: str | None) -> str:
    """Categoria provável a partir do rótulo do documento e do tipo do chamado."""
    label = (label or "").strip()
    if label in CATEGORY_BY_LABEL:
        return CATEGORY_BY_LABEL[label]
    return CATEGORY_BY_TICKET.get((ticket_type or "").strip(), "Outros")
