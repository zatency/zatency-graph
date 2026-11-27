import time

from .graph_index import TenantPropertyGraph, tokenize
from .models import (
    CitationResult,
    DocumentChunk,
    GraphEdge,
    RetrieveRequest,
    RetrieveResponse,
)
from .providers import VectorGraphStore, VoyageEmbeddingProvider

DEFAULT_SANDBOX_DOCS = [
    DocumentChunk(
        doc_id="DOC-SEC-001",
        chunk_id="SEC-001-C1",
        tenant_id="default",
        allowed_roles=["employee", "security", "admin"],
        source_title="Zero-Trust AI Governance & Data Residency Standard v3.1",
        page=4,
        entities=["Zatency Shield", "Zero-Trust", "PII", "SOC2", "VPC"],
        edges=[
            GraphEdge(source="Zatency Shield", relation="ENFORCES", target="Zero-Trust"),
            GraphEdge(source="Zero-Trust", relation="SATISFIES", target="SOC2"),
        ],
        text="All inbound LLM prompts must pass inline PII/PHI redaction via Zatency Shield in under 4ms before leaving single-tenant VPC boundaries.",
    ),
    DocumentChunk(
        doc_id="DOC-ARC-014",
        chunk_id="ARC-014-C1",
        tenant_id="default",
        allowed_roles=["employee", "engineering", "admin"],
        source_title="Zatency Graph RAG & MongoDB Atlas Vector Architecture",
        page=2,
        entities=["Zatency Graph", "MongoDB Atlas", "Voyage AI", "RBAC"],
        edges=[
            GraphEdge(source="Zatency Graph", relation="USES_VECTOR_STORE", target="MongoDB Atlas"),
            GraphEdge(source="Zatency Graph", relation="USES_EMBEDDINGS", target="Voyage AI"),
            GraphEdge(source="MongoDB Atlas", relation="ENFORCES", target="RBAC"),
        ],
        text="Zatency Graph pairs Voyage AI embeddings with MongoDB Atlas Vector Search pre-filters and Reciprocal Rank Fusion so unauthorized document chunks are never retrieved.",
    ),
    DocumentChunk(
        doc_id="DOC-FIN-009",
        chunk_id="FIN-009-C2",
        tenant_id="default",
        allowed_roles=["finance", "admin"],
        source_title="Enterprise SLM Unit Economics & TCO Benchmark Report",
        page=11,
        entities=["Zatency Forge", "SLM", "TCO", "vLLM"],
        edges=[
            GraphEdge(source="Zatency Forge", relation="TRAINS", target="SLM"),
            GraphEdge(source="SLM", relation="REDUCES", target="TCO"),
        ],
        text="Distilling repetitive extraction tasks onto quantized 8B Small Language Models reduces recurring inference spend by up to 70% at sub-45ms p99 latency.",
    ),
]


class EnterpriseGraphRagEngine:
    def __init__(self) -> None:
        self.embedder = VoyageEmbeddingProvider()
        self.store = VectorGraphStore()
        self.graph = TenantPropertyGraph()
        self._seeded = False

    async def ensure_sandbox_seeded(self) -> None:
        if not self.store.is_atlas_live and not self._seeded:
            await self.ingest(DEFAULT_SANDBOX_DOCS)
            self._seeded = True

    async def ingest(self, chunks: list[DocumentChunk]) -> int:
        texts = [c.text for c in chunks]
        embeddings = await self.embedder.embed_texts(texts, input_type="document")
        upserted = self.store.upsert_chunks(chunks, embeddings)
        self.graph.index_chunks(chunks)
        return upserted

    def delete_document(self, tenant_id: str, doc_id: str) -> int:
        removed_cids = self.store.delete_document(tenant_id, doc_id)
        self.graph.remove_doc_chunks(tenant_id, removed_cids)
        return len(removed_cids)

    async def retrieve(self, req: RetrieveRequest, request_id: str) -> RetrieveResponse:
        t0 = time.perf_counter()
        await self.ensure_sandbox_seeded()

        tokens = tokenize(req.query)
        seed_terms = set(tokens)
        for i in range(len(tokens) - 1):
            seed_terms.add(f"{tokens[i]} {tokens[i + 1]}")

        expanded_entities, graph_paths = self.graph.expand_entities(
            tenant_id=req.tenant_id,
            seed_terms=seed_terms,
            max_hops=req.graph_hops,
        )

        # Enrich query with 1-2 hop graph neighborhood terms
        extra_terms = sorted(expanded_entities - seed_terms)[:6]
        enriched_query = f"{req.query} {' '.join(extra_terms)}".strip()

        embeddings = await self.embedder.embed_texts([enriched_query], input_type="query")
        query_vec = next(iter(embeddings))

        candidates = self.store.vector_search(
            query_embedding=query_vec,
            tenant_id=req.tenant_id,
            user_roles=req.user_roles,
            limit=max(req.top_k * 3, 15),
        )

        candidate_ids = [c["chunk_id"] for c in candidates]
        lexical_map = self.graph.bm25_scores(req.tenant_id, enriched_query, candidate_ids)

        # Reciprocal Rank Fusion (RRF, k=60) combining dense + lexical rankings
        dense_ranked = sorted(candidates, key=lambda x: x["dense_score"], reverse=True)
        lexical_ranked = sorted(
            candidates, key=lambda x: lexical_map.get(x["chunk_id"], 0.0), reverse=True
        )

        dense_rank_pos: dict[str, int] = {
            c["chunk_id"]: idx + 1 for idx, c in enumerate(dense_ranked)
        }
        lexical_rank_pos: dict[str, int] = {
            c["chunk_id"]: idx + 1 for idx, c in enumerate(lexical_ranked)
        }

        fused: list[CitationResult] = []
        rrf_k = 60.0
        for item in candidates:
            cid = item["chunk_id"]
            d_rank = dense_rank_pos[cid]
            l_rank = lexical_rank_pos[cid]
            rrf = (req.dense_weight / (rrf_k + d_rank)) + (
                req.lexical_weight / (rrf_k + l_rank)
            )
            chunk_entities_lower = {e.lower() for e in item.get("entities", [])}
            relevant_edges = [
                edge
                for edge in graph_paths
                if edge[0].lower() in chunk_entities_lower
                or edge[2].lower() in chunk_entities_lower
            ]
            fused.append(
                CitationResult(
                    chunk_id=cid,
                    doc_id=item["doc_id"],
                    source_title=item["source_title"],
                    page=item["page"],
                    rrf_score=round(rrf, 6),
                    dense_score=item["dense_score"],
                    lexical_score=lexical_map.get(cid, 0.0),
                    graph_path=relevant_edges,
                    text=item["text"],
                )
            )

        fused.sort(key=lambda r: r.rrf_score, reverse=True)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

        return RetrieveResponse(
            request_id=request_id,
            query=req.query,
            mode="mongodb_atlas" if self.store.is_atlas_live else "local_sandbox",
            latency_ms=elapsed_ms,
            results=fused[: req.top_k],
            governance={
                "tenant_id": req.tenant_id,
                "enforced_roles": req.user_roles,
                "graph_hops": req.graph_hops,
                "expanded_terms": extra_terms,
                "embedding_provider": "voyage_ai" if self.embedder.is_live else "local_deterministic",
            },
        )
