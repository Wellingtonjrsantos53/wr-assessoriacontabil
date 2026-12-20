"""Financeiro: boletos enviados pela WR e confirmação de pagamento pelo cliente."""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

InvoiceStatus = Literal["Pendente", "Em análise", "Pago", "Recebido"]
INVOICE_STATUSES = ["Pendente", "Em análise", "Pago", "Recebido"]


class InvoiceFile(BaseModel):
    id: str
    name: str
    content_type: str = "application/pdf"
    size: int = 0
    storage_path: str = ""


class InvoiceEvent(BaseModel):
    at: Optional[datetime] = None
    status: str = ""
    by: str = ""          # admin | client
    note: str = ""


class Invoice(BaseModel):
    id: str
    client_id: str
    client_name: str = ""
    reference: str = ""          # competência / mês de referência
    description: str = ""
    due_date: str = ""           # ISO YYYY-MM-DD
    status: InvoiceStatus = "Pendente"
    boleto: Optional[InvoiceFile] = None
    payment_note: str = ""
    payment_informed_at: Optional[datetime] = None
    receipt: Optional[InvoiceFile] = None
    history: List[InvoiceEvent] = []
    reminder_sent_at: Optional[datetime] = None
    reminder_for: str = ""
    reminder_status: str = ""
    reminder_detail: str = ""
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class InvoiceCreate(BaseModel):
    """Enviado pelo admin no campo `data` do formulário, junto do boleto."""
    client_id: str
    reference: str = Field(default="", max_length=60)
    description: str = Field(default="", max_length=300)
    due_date: str = Field(default="", max_length=10)
    status: InvoiceStatus = "Pendente"


class InvoiceStatusUpdate(BaseModel):
    status: InvoiceStatus
    note: str = Field(default="", max_length=300)


class InvoicePayment(BaseModel):
    """Enviado pelo cliente: só informa o pagamento (comprovante é opcional)."""
    note: str = Field(default="", max_length=300)
