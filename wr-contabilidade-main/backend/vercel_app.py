"""Entrada do backend quando ele roda como serviço no Vercel.

O site institucional e as telas de login são servidos como arquivos estáticos
(frontend/public), então aqui só ficam as rotas /api — as mesmas usadas no
Shard Cloud, reaproveitando os routers e o Firestore.
"""

import os

from fastapi import APIRouter, FastAPI
from starlette.middleware.cors import CORSMiddleware

from routers.auth import router as auth_router
from routers.clients import router as clients_router
from routers.collaborators import router as collaborators_router
from routers.finance import router as finance_router
from routers.site import router as site_router
from routers.tickets import router as tickets_router

app = FastAPI(title="WR Contabilidade API")

api_router = APIRouter(prefix="/api")
api_router.include_router(auth_router)
api_router.include_router(clients_router)
api_router.include_router(tickets_router)
api_router.include_router(site_router)
api_router.include_router(collaborators_router)
api_router.include_router(finance_router)
app.include_router(api_router)


@app.get("/api/health", include_in_schema=False)
async def health():
    return {"ok": True}


app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=(os.environ.get("CORS_ORIGINS") or "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)
