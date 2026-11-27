import asyncio
import hashlib
import math
from typing import Any

import httpx
from pymongo import MongoClient, ReplaceOne

from .config import settings
from .models import DocumentChunk


def _deterministic_local_embedding(text: str, dims: int = 128) -> list[float]:
    vec = [0.0] * dims
    tokens = [t.strip(".,!?:;()[]{}\"'").lower() for t in text.split() if t.strip()]
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:2], "big") % dims
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


class VoyageEmbeddingProvider:
    """Voyage AI client with exponential backoff retry and local deterministic fallback."""

    @property
    def is_live(self) -> bool:
        return bool(settings.voyage_api_key)

    async def embed_texts(self, texts: list[str], input_type: str = "document") -> list[list[float]]:
        if not self.is_live:
            return [_deterministic_local_embedding(t) for t in texts]

        all_embeddings: list[list[float]] = []
        for i in range(0, len(texts), settings.max_batch_size):
            batch = texts[i : i + settings.max_batch_size]
            all_embeddings.extend(await self._embed_batch_with_retry(batch, input_type))
        return all_embeddings

    async def _embed_batch_with_retry(
        self, batch: list[str], input_type: str, max_retries: int = 3
    ) -> list[list[float]]:
        delay = 0.4
        async with httpx.AsyncClient(timeout=20.0) as client:
            for attempt in range(max_retries):
                resp = await client.post(
                    "https://voyageai.com",
                    headers={"Authorization": f"Bearer {settings.voyage_api_key}"},
                    json={
                        "input": batch,
                        "model": settings.voyage_model,
                        "input_type": input_type,
                    },
                )
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_retries - 1:
                    await asyncio.sleep(delay)
                    delay *= 2
                    continue
                resp.raise_for_status()
                return [item["embedding"] for item in resp.json()["data"]]
        raise RuntimeError("Voyage AI embedding batch failed after retries")


class VectorGraphStore:
    """MongoDB Atlas Vector Search store with BulkWrite upserts and local sandbox fallback."""

    def __init__(self) -> None:
        self._memory_store: list[dict[str, Any]] = []
        self._client = (
            MongoClient(
                settings.mongodb_uri,
                maxPoolSize=50,
                minPoolSize=5,
                serverSelectionTimeoutMS=5000,
                retryWrites=True,
            )
            if settings.mongodb_uri
            else None
        )

    @property
    def is_atlas_live(self) -> bool:
        return self._client is not None

    def ping(self) -> bool:
        if not self.is_atlas_live:
            return True
        self._client.admin.command("ping")
        return True

    def upsert_chunks(self, chunks: list[DocumentChunk], embeddings: list[list[float]]) -> int:
        if self.is_atlas_live:
            col = self._client[settings.mongodb_db][settings.mongodb_collection]
            ops = []
            for chunk, emb in zip(chunks, embeddings):
                doc = chunk.model_dump()
                doc["embedding"] = emb
                ops.append(
                    ReplaceOne(
                        {"tenant_id": chunk.tenant_id, "chunk_id": chunk.chunk_id},
                        doc,
                        upsert=True,
                    )
                )
            if ops:
                col.bulk_write(ops, ordered=False)
            return len(chunks)

        existing = {(d["tenant_id"], d["chunk_id"]): i for i, d in enumerate(self._memory_store)}
        for chunk, emb in zip(chunks, embeddings):
            doc = chunk.model_dump()
            doc["embedding"] = emb
            key = (chunk.tenant_id, chunk.chunk_id)
            if key in existing:
                self._memory_store[existing[key]] = doc
            else:
                self._memory_store.append(doc)
        return len(chunks)

    def delete_document(self, tenant_id: str, doc_id: str) -> list[str]:
        if self.is_atlas_live:
            col = self._client[settings.mongodb_db][settings.mongodb_collection]
            cids = [
                d["chunk_id"]
                for d in col.find({"tenant_id": tenant_id, "doc_id": doc_id}, {"chunk_id": 1})
            ]
            col.delete_many({"tenant_id": tenant_id, "doc_id": doc_id})
            return cids

        removed = [
            d["chunk_id"]
            for d in self._memory_store
            if d["tenant_id"] == tenant_id and d["doc_id"] == doc_id
        ]
        self._memory_store = [
            d
            for d in self._memory_store
            if not (d["tenant_id"] == tenant_id and d["doc_id"] == doc_id)
        ]
        return removed

    def vector_search(
        self,
        query_embedding: list[float],
        tenant_id: str,
        user_roles: list[str],
        limit: int,
    ) -> list[dict[str, Any]]:
        if self.is_atlas_live:
            col = self._client[settings.mongodb_db][settings.mongodb_collection]
            pipeline = [
                {
                    "$vectorSearch": {
                        "index": settings.mongodb_vector_index,
                        "path": "embedding",
                        "queryVector": query_embedding,
                        "numCandidates": max(limit * 12, 60),
                        "limit": limit,
                        "filter": {
                            "$and": [
                                {"tenant_id": {"$eq": tenant_id}},
                                {"allowed_roles": {"$in": user_roles}},
                            ]
                        },
                    }
                },
                {
                    "$project": {
                        "_id": 0,
                        "embedding": 0,
                        "dense_score": {"$meta": "vectorSearchScore"},
                    }
                },
            ]
            return list(col.aggregate(pipeline))

        allowed_set = set(user_roles)
        scored = []
        for doc in self._memory_store:
            if doc["tenant_id"] != tenant_id:
                continue
            if not allowed_set.intersection(doc["allowed_roles"]):
                continue
            sim = _cosine_similarity(query_embedding, doc["embedding"])
            item = {k: v for k, v in doc.items() if k != "embedding"}
            item["dense_score"] = round(max(sim, 0.0), 4)
            scored.append(item)

        scored.sort(key=lambda x: x["dense_score"], reverse=True)
        return scored[:limit]
