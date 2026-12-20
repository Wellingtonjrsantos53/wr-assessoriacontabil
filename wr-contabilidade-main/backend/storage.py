"""Anexos dos chamados no Firebase Storage (bucket do projeto wr-contabilidade).

Se o Storage ainda não estiver disponível, o arquivo cai para o disco do app
(/app/data no Shard Cloud, /tmp no Vercel) para nada quebrar na hora do upload.
"""

import logging
import os
from pathlib import Path

from lib.db import PROJECT_ID, ensure_app

logger = logging.getLogger(__name__)

APP_NAME = "wr-contabilidade"
BUCKET_NAME = (os.environ.get("FIREBASE_STORAGE_BUCKET") or "").strip() or (
    f"{PROJECT_ID}.firebasestorage.app" if PROJECT_ID else ""
)


def _default_data_dir() -> str:
    """No Shard Cloud os anexos ficam em /app/data; no Vercel só /tmp é gravável."""
    configured = (os.environ.get("DATA_DIR") or "").strip()
    if configured:
        return configured
    return "/app/data" if Path("/app").is_dir() else "/tmp/wr-data"


DATA_DIR = Path(_default_data_dir())
FILES_DIR = DATA_DIR / "files"

_bucket_handle = None
_bucket_ready = True


def _bucket():
    """Bucket do Firebase Storage, ou None quando não está disponível."""
    global _bucket_handle, _bucket_ready
    if _bucket_handle is not None or not _bucket_ready:
        return _bucket_handle
    if not BUCKET_NAME:
        _bucket_ready = False
        return None
    try:
        from firebase_admin import storage as fb_storage

        ensure_app()
        _bucket_handle = fb_storage.bucket(BUCKET_NAME)
    except Exception as exc:  # noqa: BLE001 - sem Storage o app segue no disco local
        logger.warning("Firebase Storage indisponível (%s): usando disco local", exc)
        _bucket_ready = False
        _bucket_handle = None
    return _bucket_handle


def _target(path: str) -> Path:
    relative = str(path).replace("\\", "/").lstrip("/")
    target = (FILES_DIR / relative).resolve()
    if FILES_DIR.resolve() != target.parent and FILES_DIR.resolve() not in target.parents:
        raise RuntimeError("caminho de arquivo inválido")
    return target


def _put_local(path: str, data: bytes) -> dict:
    target = _target(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return {"path": path, "size": len(data), "etag": ""}


def put_object(path: str, data: bytes, content_type: str) -> dict:
    """Grava o arquivo (sobrescreve se já existir). Retorna {"path", "size", "etag"}."""
    bucket = _bucket()
    if bucket is not None:
        try:
            blob = bucket.blob(path)
            blob.upload_from_string(data, content_type=content_type)
            return {"path": path, "size": len(data), "etag": getattr(blob, "etag", "") or ""}
        except Exception as exc:  # noqa: BLE001 - tenta o disco antes de desistir
            logger.warning("envio ao Firebase Storage falhou (%s): gravando no disco", exc)
    return _put_local(path, data)


def get_object(path: str) -> tuple[bytes, str]:
    """Lê o arquivo. Retorna (conteúdo, content_type)."""
    bucket = _bucket()
    if bucket is not None:
        try:
            blob = bucket.blob(path)
            if blob.exists():
                return blob.download_as_bytes(), blob.content_type or "application/octet-stream"
        except Exception as exc:  # noqa: BLE001 - pode estar só no disco local
            logger.warning("leitura no Firebase Storage falhou (%s): tentando disco local", exc)
    target = _target(path)
    if not target.is_file():
        raise RuntimeError("arquivo não encontrado")
    return target.read_bytes(), "application/octet-stream"
