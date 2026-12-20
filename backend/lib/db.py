"""Camada de dados do WR Contabilidade: Firestore (Firebase) no lugar do MongoDB local.

Os routers continuam usando a mesma API no estilo Mongo (find_one, insert_one,
update_one com $set / $push / $inc / $setOnInsert), traduzida aqui para o Firestore,
para que todos os dados fiquem no projeto Firebase do escritório.
"""

import asyncio
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

import firebase_admin  # noqa: E402
from firebase_admin import credentials, firestore  # noqa: E402

logger = logging.getLogger(__name__)

PROJECT_ID = (os.environ.get("FIREBASE_PROJECT_ID") or "").strip()
CLIENT_EMAIL = (os.environ.get("FIREBASE_CLIENT_EMAIL") or "").strip()
PRIVATE_KEY = (os.environ.get("FIREBASE_PRIVATE_KEY") or "").strip()
SERVICE_ACCOUNT_JSON = (os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON") or "").strip()

NOT_CONFIGURED = (
    "Firebase não configurado: defina FIREBASE_PROJECT_ID, FIREBASE_CLIENT_EMAIL e "
    "FIREBASE_PRIVATE_KEY nas variáveis de ambiente do app."
)


def _private_key() -> str:
    key = PRIVATE_KEY.replace("\\n", "\n").strip()
    if key and not key.endswith("\n"):
        key += "\n"
    return key


def _credential():
    if SERVICE_ACCOUNT_JSON:
        info = json.loads(SERVICE_ACCOUNT_JSON)
        info["private_key"] = (info.get("private_key") or "").replace("\\n", "\n")
        return credentials.Certificate(info)
    if PROJECT_ID and CLIENT_EMAIL and _private_key():
        return credentials.Certificate(
            {
                "type": "service_account",
                "project_id": PROJECT_ID,
                "client_email": CLIENT_EMAIL,
                "private_key": _private_key(),
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        )
    return None


_client = None


def ensure_app():
    """Inicializa o app do Firebase (uma vez) e devolve a credencial usada."""
    if firebase_admin._apps:  # noqa: SLF001 - documented way to avoid double init
        return firebase_admin.get_app()
    cred = _credential()
    if cred is None:
        raise RuntimeError(NOT_CONFIGURED)
    return firebase_admin.initialize_app(cred)


def _firestore():
    """Lazy singleton: o app sobe mesmo antes de a chave do Firebase existir."""
    global _client
    if _client is None:
        ensure_app()
        _client = firestore.client()
    return _client


# --- conversão de tipos -------------------------------------------------------


def _enc(value, in_array: bool = False):
    """Datas viram UTC sem tzinfo; array dentro de array vira mapa (o Firestore não aceita)."""
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value
    if isinstance(value, dict):
        return {k: _enc(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        items = [_enc(v, in_array=True) for v in value]
        return {"_list": items} if in_array else items
    return value


def _dec(value):
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, dict):
        if set(value) == {"_list"}:
            return [_dec(v) for v in value["_list"]]
        return {k: _dec(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_dec(v) for v in value]
    return value


def _matches(doc: dict, query: dict) -> bool:
    for key, cond in (query or {}).items():
        value = doc.get(key)
        if isinstance(cond, dict):
            for op, target in cond.items():
                if op == "$ne" and value == target:
                    return False
                if op == "$in" and value not in target:
                    return False
                if op == "$gte" and not (value is not None and value >= target):
                    return False
                if op == "$lte" and not (value is not None and value <= target):
                    return False
                if op == "$gt" and not (value is not None and value > target):
                    return False
                if op == "$lt" and not (value is not None and value < target):
                    return False
        elif value != cond:
            return False
    return True


def _simple_equality(query: dict):
    """Primeiro filtro simples (campo == valor) para empurrar ao Firestore."""
    for key, cond in (query or {}).items():
        if key == "_id" or isinstance(cond, dict):
            continue
        if isinstance(cond, (str, int, float, bool)):
            return key, cond
    return None


def _sort_key(value):
    if value is None:
        return (1, 0.0, "")
    if isinstance(value, datetime):
        return (0, value.timestamp(), "")
    if isinstance(value, (int, float)):
        return (0, float(value), "")
    return (0, 0.0, str(value))


def _project(doc: dict | None, projection):
    if doc is None or projection is None:
        return doc
    if isinstance(projection, dict):
        if any(projection.values()):
            return {k: doc[k] for k, v in projection.items() if v and k in doc}
        return {k: v for k, v in doc.items() if k not in projection}
    if isinstance(projection, (list, tuple, set)):
        return {k: doc[k] for k in projection if k in doc}
    return doc


def _apply(doc: dict, update: dict, insert: bool) -> dict:
    data = {k: v for k, v in doc.items() if k != "_id"}
    for op, payload in (update or {}).items():
        if op == "$set":
            data.update(payload)
        elif op == "$setOnInsert":
            if insert:
                data.update(payload)
        elif op == "$push":
            for field, spec in payload.items():
                items = list(data.get(field) or [])
                if isinstance(spec, dict) and "$each" in spec:
                    items.extend(spec["$each"])
                else:
                    items.append(spec)
                data[field] = items
        elif op == "$inc":
            for field, delta in payload.items():
                data[field] = (data.get(field) or 0) + delta
        else:  # pragma: no cover - nenhum router usa outra operação
            raise RuntimeError(f"operação de update não suportada: {op}")
    return data


class _Result:
    def __init__(self, matched: int = 0, deleted: int = 0):
        self.matched_count = matched
        self.modified_count = matched
        self.deleted_count = deleted


class _Cursor:
    """Resultado de find(): aceita .sort()/.limit() e devolve a lista com await .to_list()."""

    def __init__(self, collection: "Collection", query: dict, projection):
        self._collection = collection
        self._query = query or {}
        self._projection = projection
        self._sort = None
        self._limit = None

    def sort(self, key, direction=1):
        self._sort = (key, direction)
        return self

    def limit(self, count):
        self._limit = count
        return self

    async def to_list(self, length=None):
        docs = await self._collection._fetch(self._query)  # noqa: SLF001
        if self._sort:
            key, direction = self._sort
            docs.sort(key=lambda d: _sort_key(d.get(key)), reverse=(direction == -1))
        if length is not None:
            docs = docs[:length]
        if self._limit is not None:
            docs = docs[: self._limit]
        return [_project(d, self._projection) for d in docs]


class Collection:
    def __init__(self, name: str):
        self.name = name

    def _ref(self):
        return _firestore().collection(self.name)

    # --- leitura ---

    def _fetch_sync(self, query: dict) -> list[dict]:
        ref = self._ref()
        query = query or {}
        docs: list[dict] = []
        doc_id = query.get("_id")
        if isinstance(doc_id, str):
            snap = ref.document(doc_id).get()
            if snap.exists:
                doc = _dec(snap.to_dict() or {})
                doc["_id"] = snap.id
                docs.append(doc)
        else:
            simple = _simple_equality(query)
            stream = ref.where(simple[0], "==", _enc(simple[1])).stream() if simple else ref.stream()
            for snap in stream:
                doc = _dec(snap.to_dict() or {})
                doc["_id"] = snap.id
                docs.append(doc)
        return [d for d in docs if _matches(d, query)]

    async def _fetch(self, query: dict | None = None) -> list[dict]:
        return await asyncio.to_thread(self._fetch_sync, query or {})

    def find(self, query: dict | None = None, projection=None) -> _Cursor:
        return _Cursor(self, query or {}, projection)

    async def find_one(self, query: dict | None = None, projection=None):
        docs = await self._fetch(query)
        return _project(docs[0], projection) if docs else None

    async def count_documents(self, query: dict | None = None) -> int:
        return len(await self._fetch(query))

    # --- escrita ---

    def _set_sync(self, doc_id: str, data: dict) -> None:
        self._ref().document(doc_id).set(_enc(data))

    def _delete_sync(self, doc_id: str) -> None:
        self._ref().document(doc_id).delete()

    def _inc_upsert_sync(self, doc_id: str, increments: dict) -> dict:
        ref = self._ref().document(doc_id)

        @firestore.transactional
        def _run(transaction):
            snap = ref.get(transaction=transaction)
            data = (snap.to_dict() or {}) if snap.exists else {}
            for field, delta in increments.items():
                data[field] = (data.get(field) or 0) + delta
            transaction.set(ref, _enc(data))
            return data

        return _dec(_run(_firestore().transaction()))

    async def insert_one(self, document: dict):
        doc = dict(document)
        doc_id = str(doc.pop("_id", None) or doc.get("id") or uuid.uuid4())
        await asyncio.to_thread(self._set_sync, doc_id, doc)
        return _Result(1)

    async def update_one(self, query: dict, update: dict, upsert: bool = False):
        docs = await self._fetch(query)
        if not docs:
            if not upsert:
                return _Result(0)
            base = {
                k: v
                for k, v in (query or {}).items()
                if not k.startswith("$") and isinstance(v, (str, int, float, bool))
            }
            base.update(_apply({}, update, insert=True))
            doc_id = str((query or {}).get("_id") or base.get("id") or uuid.uuid4())
            base.pop("_id", None)
            await asyncio.to_thread(self._set_sync, doc_id, base)
            return _Result(1)
        doc = docs[0]
        merged = _apply(doc, update, insert=False)
        doc_id = str(doc.get("_id") or merged.get("id") or uuid.uuid4())
        merged.pop("_id", None)
        await asyncio.to_thread(self._set_sync, doc_id, merged)
        return _Result(1)

    async def find_one_and_update(
        self, query: dict, update: dict, upsert: bool = False, projection=None, return_document=True, **kwargs
    ):
        doc_id = (query or {}).get("_id")
        if isinstance(doc_id, str) and set(update or {}) == {"$inc"}:
            data = await asyncio.to_thread(self._inc_upsert_sync, doc_id, update["$inc"])
            data["_id"] = doc_id
            return _project(data, projection)
        result = await self.update_one(query, update, upsert=upsert)
        if not result.matched_count:
            return None
        docs = await self._fetch(query)
        return _project(docs[0], projection) if docs else None

    async def delete_one(self, query: dict):
        docs = await self._fetch(query)
        if not docs:
            return _Result(0)
        await asyncio.to_thread(self._delete_sync, str(docs[0]["_id"]))
        return _Result(0, 1)

    async def delete_many(self, query: dict | None = None):
        docs = await self._fetch(query)
        for doc in docs:
            await asyncio.to_thread(self._delete_sync, str(doc["_id"]))
        return _Result(0, len(docs))


class _Database:
    def __getitem__(self, name: str) -> Collection:
        return Collection(name)

    def __getattr__(self, name: str) -> Collection:
        if name.startswith("_"):
            raise AttributeError(name)
        return Collection(name)


class _ClientHandle:
    def close(self) -> None:  # compatibilidade com o antigo client do motor
        return None


db = _Database()
client = _ClientHandle()


async def ensure_indexes() -> None:
    """O Firestore indexa tudo automaticamente; mantido para o boot não quebrar."""
    return None
