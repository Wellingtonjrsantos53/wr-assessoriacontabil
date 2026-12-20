from datetime import datetime
from typing import List, Literal

from pydantic import BaseModel, Field

TicketStatus = Literal["Aberto", "Em atendimento", "Aguardando informações", "Concluído"]


class TicketFile(BaseModel):
    id: str
    name: str
    label: str = ""
    category: str = ""
    size: int = 0


class Ticket(BaseModel):
    id: str
    protocol: str
    client_id: str
    client_name: str
    type: str
    cnpj: str
    company: str
    collaborator: str = ""
    owner: str = ""
    title: str
    fields: List[List[str]] = []
    description: str = ""
    request_first: bool = False
    supplement: str = ""
    status: TicketStatus = "Aberto"
    response: str = ""
    client_files: List[TicketFile] = []
    files: List[TicketFile] = []
    created_at: datetime
    updated_at: datetime


class TicketCreate(BaseModel):
    """Sent as the `data` JSON form field next to the uploaded files."""
    type: str = Field(min_length=1, max_length=60)
    cnpj: str = Field(min_length=14, max_length=20)
    company: str = Field(min_length=1, max_length=160)
    collaborator: str = Field(default="", max_length=200)
    owner: str = Field(default="", max_length=160)
    fields: List[List[str]] = Field(default=[], max_length=20)
    description: str = Field(default="", max_length=1500)
    request_first: bool = False
    labels: List[str] = Field(default=[], max_length=20)  # one label per uploaded file, same order
    categories: List[str] = Field(default=[], max_length=20)  # one category per uploaded file, same order


class TicketSupplement(BaseModel):
    supplement: str = Field(min_length=1, max_length=1500)
    labels: List[str] = Field(default=[], max_length=20)
    categories: List[str] = Field(default=[], max_length=20)


class TicketAdminUpdate(BaseModel):
    status: TicketStatus
    response: str = Field(default="", max_length=3000)
    categories: List[str] = Field(default=[], max_length=20)
