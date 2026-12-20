from datetime import datetime
from typing import Any, Dict

from pydantic import BaseModel, Field


class ContactCreate(BaseModel):
    cnpj: str = Field(default="", max_length=20)
    empresa: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=150)
    telefone: str = Field(default="", max_length=30)
    regime: str = Field(default="", max_length=60)
    colaboradores: str = Field(default="", max_length=30)
    servico: str = Field(default="", max_length=120)
    mensagem: str = Field(default="", max_length=3000)
    logradouro: str = Field(default="", max_length=160)
    numero: str = Field(default="", max_length=20)
    bairro: str = Field(default="", max_length=100)
    cidade: str = Field(default="", max_length=100)
    uf: str = Field(default="", max_length=2)
    cep: str = Field(default="", max_length=12)


class ContactMessage(BaseModel):
    id: str
    cnpj: str = ""
    empresa: str
    email: str
    telefone: str = ""
    regime: str = ""
    colaboradores: str = ""
    servico: str = ""
    mensagem: str = ""
    endereco: str = ""
    read: bool = False
    created_at: datetime


class SiteContent(BaseModel):
    content: Dict[str, Any] | None = None
    updated_at: datetime | None = None
