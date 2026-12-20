"""Conteúdo publicado do site (galeria, serviços, temas) guardado no Firestore em blocos.

O Firestore limita cada documento a 1 MB e o conteúdo do site pode chegar a 12 MB
(imagens em base64), então o JSON é dividido em blocos de ~700 mil caracteres e
remontado na leitura.
"""

import json
from datetime import datetime, timezone

from lib.db import db

CHUNK_SIZE = 700_000
MAX_CHUNKS = 60


def _parse_dt(value) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


async def read_content() -> tuple[dict, datetime | None]:
    """Devolve (conteúdo, data da última publicação)."""
    docs = await db.site_content_chunks.find({}).sort("index", 1).to_list(MAX_CHUNKS)
    if docs:
        raw = "".join(str(doc.get("data") or "") for doc in docs)
        try:
            payload = json.loads(raw)
        except ValueError:
            return {}, None
        content = payload.get("content")
        return (content if isinstance(content, dict) else {}), _parse_dt(payload.get("updated_at"))

    legacy = await db.site_content.find_one({"_id": "published"})
    if not legacy:
        return {}, None
    return legacy.get("content") or {}, legacy.get("updated_at")


async def write_content(content: dict) -> datetime:
    """Substitui o conteúdo publicado e devolve a data gravada."""
    now = datetime.now(timezone.utc)
    raw = json.dumps({"content": content, "updated_at": now.isoformat()}, ensure_ascii=False)
    chunks = [raw[i : i + CHUNK_SIZE] for i in range(0, len(raw), CHUNK_SIZE)] or [""]
    await db.site_content_chunks.delete_many({})
    for index, part in enumerate(chunks):
        await db.site_content_chunks.insert_one(
            {"_id": f"chunk-{index:04d}", "index": index, "data": part}
        )
    await db.site_content.delete_many({})
    return now
