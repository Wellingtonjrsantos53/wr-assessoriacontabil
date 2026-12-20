from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class ClientCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    username: str = Field(min_length=3, max_length=60)
    password: str = Field(min_length=6, max_length=200)
    cnpj: str = Field(default="", max_length=20)
    email: str = Field(default="", max_length=150)
    phone: str = Field(default="", max_length=30)


class ClientUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    username: Optional[str] = Field(default=None, min_length=3, max_length=60)
    password: Optional[str] = Field(default=None, min_length=6, max_length=200)
    cnpj: Optional[str] = Field(default=None, max_length=20)
    email: Optional[str] = Field(default=None, max_length=150)
    phone: Optional[str] = Field(default=None, max_length=30)
    active: Optional[bool] = None


class ClientOut(BaseModel):
    id: str
    name: str
    username: str
    cnpj: str = ""
    email: str = ""
    phone: str = ""
    active: bool = True
    created_at: datetime


class ClientMe(BaseModel):
    id: str
    name: str
    username: str
    cnpj: str = ""
    email: str = ""
    phone: str = ""
