# Zatency Graph

**Permission-aware Hybrid Graph RAG Engine for Regulated Enterprises.**

Combines **MongoDB Atlas Vector Search**, **Voyage AI** embeddings, entity-graph expansion, and pre-retrieval document-level RBAC with inline source citations.

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://python.org)
[![MongoDB Atlas](https://img.shields.io/badge/MongoDB-Atlas%20Vector%20Search-00ED64?logo=mongodb&logoColor=white)](https://mongodb.com)
[![Engineered by Zatency](https://img.shields.io/badge/Engineered%20by-Zatency-0f172a.svg)](https://zatency.com)

---

## Architecture Overview

Standard vector-only RAG pipelines fail in regulated enterprises due to unauthorized document leakage, exact-identifier misses, and ungrounded hallucinations. **Zatency Graph** enforces security and hybrid precision at the retrieval boundary before any context reaches an LLM:

```text
                       ┌──────────────────────────────────────┐
                       │  Client / Agent (Zatency Flow / App) │
                       │  Headers: Authorization, X-Request-ID│
                       └──────────────────┬───────────────────┘
                                          │ POST /v1/retrieve
                                          ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              Zatency Graph Engine                               │
│                                                                                 │
│  1. Entity & Graph Expansion   ──► BFS 1–3 hop traversal (TenantPropertyGraph)  │
│  2. Dense Vector Retrieval     ──► Voyage AI + MongoDB Atlas ($vectorSearch)    │
│                                    [Pre-filtered by tenant_id & allowed_roles]  │
│  3. Lexical & Hybrid Fusion    ──► BM25 + Reciprocal Rank Fusion (RRF, k=60)    │
└─────────────────────────────────────────┬───────────────────────────────────────┘
                                          │
                                          ▼
                       ┌──────────────────────────────────────┐
                       │  Grounded Citations + Graph Paths    │
                       │  (doc_id, source_title, page, score) │
                       └──────────────────────────────────────┘
```

### Core Capabilities
* **Pre-Retrieval Document-Level RBAC:** Propagates `tenant_id` and `user_roles` directly into MongoDB Atlas `$vectorSearch` pre-filters—restricted records are excluded at index scan time.
* **Hybrid RRF + Multi-Hop Property Graph:** Fuses **Voyage AI** dense embeddings, BM25 lexical scoring, and BFS entity-graph traversal (`1–3` hops) via Reciprocal Rank Fusion (`k=60`).
* **Verifiable Inline Citations:** Every retrieved chunk includes canonical `doc_id`, `chunk_id`, `source_title`, `page`, traversed `graph_path` triples, and component relevance scores.
* **Zero-Config Local Sandbox:** Boots immediately out-of-the-box with pre-seeded enterprise policy documents and deterministic local embeddings—zero external API keys required for local CI/CD.

---

## Quickstart (30 Seconds)

### Option 1: Run with Docker (Recommended)
```bash
docker build -t zatency-graph .

# 1. Local Sandbox Mode (zero external dependencies)
docker run -p 8081:8081 zatency-graph

# 2. Production Mode (MongoDB Atlas Vector Search + Voyage AI)
docker run -p 8081:8081 \
  -e MONGODB_URI="mongodb+srv://user:pass@cluster.mongodb.net/" \
  -e VOYAGE_API_KEY="pa-your-voyage-api-key" \
  -e GRAPH_GATEWAY_KEY="zgk-your-secret-gateway-key" \
  zatency-graph
```

### Option 2: Run from Source
```bash
git clone https://github.com/zatency/zatency-graph.git
cd zatency-graph
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ruff check src tests
python -m pytest -v
uvicorn src.main:app --host 0.0.0.0 --port 8081
```

---

## MongoDB Atlas Vector Index Setup

When connecting to a production **MongoDB Atlas** cluster, create a Vector Search index named `zatency_vector_index` on your target collection (`zatency_graph.knowledge_chunks`) using the following definition so RBAC pre-filtering executes natively:

```json
{
  "fields": [
    {
      "type": "vector",
      "path": "embedding",
      "numDimensions": 1024,
      "similarity": "cosine"
    },
    {
      "type": "filter",
      "path": "tenant_id"
    },
    {
      "type": "filter",
      "path": "allowed_roles"
    }
  ]
}
```
*(Note: Set `numDimensions` to `1024` for `voyage-3` / `voyage-3-large`, or `512` for `voyage-3-lite`.)*

---

## API Reference

### 1. Ingest Knowledge Chunks (`POST /v1/ingest`)
```bash
curl -X POST http://localhost:8081/v1/ingest \
  -H "Content-Type: application/json" \
  -d '{
    "documents": [
      {
        "doc_id": "POL-2026-04",
        "chunk_id": "POL-2026-04-C1",
        "tenant_id": "acme-corp",
        "allowed_roles": ["compliance", "admin"],
        "source_title": "EU AI Act & SOC 2 Data Governance Policy",
        "page": 3,
        "entities": ["Zatency Shield", "EU AI Act", "SOC2"],
        "edges": [
          {"source": "Zatency Shield", "relation": "ENFORCES", "target": "EU AI Act"}
        ],
        "text": "All high-risk inference workloads must log immutable WORM audit traces."
      }
    ]
  }'
```

### 2. Permission-Aware Hybrid Retrieval (`POST /v1/retrieve`)
```bash
curl -X POST http://localhost:8081/v1/retrieve \
  -H "Content-Type: application/json" \
  -d '{
    "query": "How does Zatency Graph enforce RBAC with MongoDB Atlas and Voyage AI?",
    "tenant_id": "default",
    "user_roles": ["employee"],
    "top_k": 3,
    "graph_hops": 2
  }'
```

**Sample Response:**
```json
{
  "request_id": "zg-8f4a21c90b12",
  "query": "How does Zatency Graph enforce RBAC with MongoDB Atlas and Voyage AI?",
  "mode": "local_sandbox",
  "latency_ms": 1.42,
  "results": [
    {
      "chunk_id": "ARC-014-C1",
      "doc_id": "DOC-ARC-014",
      "source_title": "Zatency Graph RAG & MongoDB Atlas Vector Architecture",
      "page": 2,
      "rrf_score": 0.016393,
      "dense_score": 0.7143,
      "lexical_score": 2.8412,
      "graph_path": [
        ["Zatency Graph", "USES_VECTOR_STORE", "MongoDB Atlas"],
        ["MongoDB Atlas", "ENFORCES", "RBAC"]
      ],
      "text": "Zatency Graph pairs Voyage AI embeddings with MongoDB Atlas Vector Search pre-filters and Reciprocal Rank Fusion so unauthorized document chunks are never retrieved."
    }
  ],
  "governance": {
    "tenant_id": "default",
    "enforced_roles": ["employee"],
    "graph_hops": 2,
    "expanded_terms": ["mongodb atlas", "rbac", "voyage ai"],
    "embedding_provider": "local_deterministic"
  }
}
```

### 3. Delete Document by Tenant (`DELETE /v1/documents`)
```bash
curl -X DELETE http://localhost:8081/v1/documents \
  -H "Content-Type: application/json" \
  -d '{"tenant_id": "acme-corp", "doc_id": "POL-2026-04"}'
```

---

## Configuration

| Environment Variable | Default | Description |
| :--- | :--- | :--- |
| `BIND_HOST` | `0.0.0.0` | Network interface bind address. |
| `BIND_PORT` | `8081` | HTTP server listen port. |
| `MONGODB_URI` | *(empty — Sandbox Mode)* | MongoDB Atlas connection string (`mongodb+srv://...`). |
| `MONGODB_DB` | `zatency_graph` | Target MongoDB database name. |
| `MONGODB_COLLECTION` | `knowledge_chunks` | Collection storing chunks, ACL arrays, and embeddings. |
| `MONGODB_VECTOR_INDEX` | `zatency_vector_index` | Atlas Vector Search index name. |
| `VOYAGE_API_KEY` | *(empty — local fallback)* | Voyage AI API key. |
| `VOYAGE_MODEL` | `voyage-3` | Voyage AI embedding model (`voyage-3`, `voyage-3-large`, `voyage-3-lite`). |
| `GRAPH_GATEWAY_KEY` | *(empty — open local mode)* | Constant-time Bearer token (`zgk-...`) enforced on `/v1/*` endpoints. |

---

## Security & Observability
* **Security:** Runs as a non-root container user (`zatency`), enforces constant-time API key comparison (`hmac.compare_digest`), and injects `X-Content-Type-Options: nosniff` and `Cache-Control: no-store` on all responses. See [SECURITY.md](SECURITY.md) for vulnerability disclosures.
* **`GET /health`** — Liveness probe and active storage mode (`mongodb_atlas` vs. `local_sandbox`).
* **`GET /ready`** — Readiness probe verifying backing store connectivity.
* **`GET /metrics`** — Prometheus exposition endpoint (`zatency_graph_requests_total`, `zatency_graph_retrieval_seconds`).

---

## Open-Core vs. Enterprise Edition

| Capability | Community Edition (Apache 2.0) | Zatency Graph Enterprise |
| :--- | :---: | :---: |
| MongoDB Atlas Vector Search & Voyage AI retrieval | ✅ | ✅ |
| Pre-retrieval `tenant_id` & `allowed_roles` RBAC filters | ✅ | ✅ |
| Hybrid RRF (Dense + BM25) & multi-hop property graph | ✅ | ✅ |
| Inline source citations (`doc_id`, `page`, `graph_path`) | ✅ | ✅ |
| Automated PDF / Office / OCR layout-aware ingestion | Roadmap | ✅ |
| Live OAuth2 / OIDC IdP group sync (Okta, Entra ID) | — | ✅ |
| NLI sentence-level hallucination & grounding verifier | — | ✅ |
| Immutable SOC 2 / HIPAA / EU AI Act retrieval audit logs | — | ✅ |

Need dedicated VPC deployment, custom ontology extraction, or enterprise SLAs?  
👉 **[Schedule an Architecture Session at zatency.com](https://zatency.com/contact)**


## License
Licensed under the [Apache License 2.0](LICENSE).