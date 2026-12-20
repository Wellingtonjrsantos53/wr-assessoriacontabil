"""WR Contabilidade — API + site institucional + painéis de login num único endereço.

O site (frontend/public/wr) é servido em /wr, as telas de login em /admin/login e
/cliente/login, e a API continua em /api — tudo na mesma origem, então o cookie de
sessão e o fetch relativo do site funcionam sem CORS.
"""

import asyncio
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import List

from dotenv import load_dotenv
from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.cors import CORSMiddleware

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

from lib.db import db  # noqa: E402
from routers.auth import router as auth_router, seed_admin  # noqa: E402
from routers.clients import router as clients_router  # noqa: E402
from routers.collaborators import router as collaborators_router  # noqa: E402
from routers.finance import router as finance_router  # noqa: E402
from lib.reminders import reminder_loop  # noqa: E402
from routers.site import router as site_router  # noqa: E402
from routers.tickets import router as tickets_router  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

PUBLIC_DIR = ROOT_DIR.parent / "frontend" / "public"
SITE_DIR = PUBLIC_DIR / "wr"
ADMIN_PAGE = PUBLIC_DIR / "admin" / "login.html"
CLIENT_PAGE = PUBLIC_DIR / "cliente" / "login.html"

# O painel do Shard Cloud abre os apps num iframe em https://shardcloud.app.
FRAME_HEADERS = {"Content-Security-Policy": "frame-ancestors 'self' https://shardcloud.app"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await seed_admin()
        logger.info("administrador verificado no Firestore")
    except Exception as exc:  # sem chave do Firebase ainda: o site continua no ar
        logger.warning("administrador não pôde ser semeado agora: %s", exc)
    reminders_task = asyncio.create_task(reminder_loop())
    try:
        yield
    finally:
        reminders_task.cancel()


app = FastAPI(lifespan=lifespan)

api_router = APIRouter(prefix="/api")


class StatusCheck(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_name: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class StatusCheckCreate(BaseModel):
    client_name: str


@api_router.get("/")
async def root():
    return {"message": "WR Contabilidade API"}


@api_router.get("/health")
async def health():
    return {"ok": True}


@api_router.post("/status", response_model=StatusCheck)
async def create_status_check(input: StatusCheckCreate):
    status_obj = StatusCheck(**input.model_dump())
    await db.status_checks.insert_one(status_obj.model_dump())
    return status_obj


@api_router.get("/status", response_model=List[StatusCheck])
async def get_status_checks():
    docs = await db.status_checks.find({}).to_list(1000)
    return [StatusCheck(**{k: v for k, v in doc.items() if k != "_id"}) for doc in docs]


api_router.include_router(auth_router)
api_router.include_router(clients_router)
api_router.include_router(tickets_router)
api_router.include_router(site_router)
api_router.include_router(collaborators_router)
api_router.include_router(finance_router)

app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=(os.environ.get("CORS_ORIGINS") or "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


def _page(target: Path) -> HTMLResponse:
    return HTMLResponse(target.read_text(encoding="utf-8"), headers=FRAME_HEADERS)


@app.get("/", include_in_schema=False)
async def home():
    return RedirectResponse("/wr/index.html")


@app.get("/admin", include_in_schema=False)
@app.get("/admin/login", include_in_schema=False)
async def admin_login():
    return _page(ADMIN_PAGE)


@app.get("/cliente", include_in_schema=False)
@app.get("/cliente/login", include_in_schema=False)
async def client_login():
    return _page(CLIENT_PAGE)


def _file_route(target: Path):
    async def _serve():
        return FileResponse(target)

    return _serve

    return _serve


for _icon in (
    "favicon.ico",
    "favicon.svg",
    "favicon-16x16.png",
    "favicon-32x32.png",
    "apple-touch-icon.png",
    "icons.svg",
):
    _icon_path = PUBLIC_DIR / _icon
    if _icon_path.is_file():
        app.add_api_route(f"/{_icon}", _file_route(_icon_path), include_in_schema=False)

if SITE_DIR.is_dir():
    app.mount("/wr", StaticFiles(directory=str(SITE_DIR), html=True), name="wr")
else:  # pragma: no cover - só acontece se o ZIP vier sem o site
    logger.error("site institucional não encontrado em %s", SITE_DIR)
