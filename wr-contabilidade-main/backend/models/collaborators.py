from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class Exame(BaseModel):
    ultimo: str = ""        # ISO date YYYY-MM-DD
    vencimento: str = ""    # ISO date
    tipo: str = ""


class Ferias(BaseModel):
    aquisitivo_inicio: str = ""
    aquisitivo_fim: str = ""
    avos: str = ""
    data_limite: str = ""
    status: str = ""         # P, A, V, S, PD, E - P, E - A, E - V
    ultimas_ferias: str = ""


class CollaboratorInput(BaseModel):
    matricula: str = Field(min_length=1, max_length=20)
    nome: str = Field(min_length=1, max_length=160)
    cpf: str = Field(default="", max_length=20)
    nascimento: str = Field(default="", max_length=10)
    cargo: str = Field(default="", max_length=120)
    admissao: str = Field(default="", max_length=10)
    telefone: str = Field(default="", max_length=30)
    exame: Optional[Exame] = None    # replaces the first exam when given
    ferias: Optional[Ferias] = None  # replaces the first vacation period when given


class VacationPlanInput(BaseModel):
    """Programação de férias feita pelo cliente (limitada à data limite do período)."""
    inicio: str = Field(min_length=10, max_length=10)   # ISO YYYY-MM-DD
    dias: int = Field(ge=1, le=30)
    abono: bool = False
    observacao: str = Field(default="", max_length=500)


class VacationPlan(BaseModel):
    id: str
    client_id: str
    collaborator_id: str
    matricula: str = ""
    nome: str = ""
    inicio: str
    dias: int
    abono: bool = False
    observacao: str = ""
    status: str = "Programada"      # Programada | Cancelada
    data_limite: str = ""
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class Collaborator(BaseModel):
    id: str
    client_id: str
    matricula: str
    nome: str
    cpf: str = ""
    nascimento: str = ""
    cargo: str = ""
    admissao: str = ""
    telefone: str = ""
    exames: List[Exame] = []
    ferias: List[Ferias] = []
    # computed on the server from today's date
    exame_dias: Optional[int] = None
    ferias_atual: Optional[Ferias] = None
    ferias_dias: Optional[int] = None
    planejamento: Optional[VacationPlan] = None


class CollaboratorList(BaseModel):
    today: str
    items: List[Collaborator]


class ImportedFile(BaseModel):
    name: str
    kind: str          # dados | ferias | exames | desconhecido
    company: str = ""
    cnpj: str = ""
    rows: int = 0


class ImportResult(BaseModel):
    files: List[ImportedFile]
    created: int
    updated: int
    warnings: List[str] = []
