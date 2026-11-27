# zatency-graph — Permission-Aware Hybrid Graph RAG Engine

**Pre-Retrieval Document-Level RBAC, MongoDB Atlas Vector Search, Voyage AI Dense Embeddings, BM25 Lexical Scoring, and Multi-Hop Property Graph Traversal with Verifiable Inline Citations.**

[![Zatency Platform](https://img.shields.io/badge/Zatency-Platform_v4.2-0F172A?style=flat-square&logo=googlechrome&logoColor=white)](https://zatency.com)
[![Port](https://img.shields.io/badge/Default_Port-8081-2563EB?style=flat-square&logo=fastapi&logoColor=white)](#api-reference)
[![License](https://img.shields.io/badge/License-Apache_2.0-22C55E?style=flat-square&logo=apache&logoColor=white)](https://www.apache.org/licenses/LICENSE-2.0)
[![Vector Store](https://img.shields.io/badge/MongoDB-Atlas_Vector_Search-00ED64?style=flat-square&logo=mongodb&logoColor=white)](#mongodb-atlas-vector-index-setup)
[![Python](https://img.shields.io/badge/Python-3.11_plus-3776AB?style=flat-square&logo=python&logoColor=white)](#quickstart)

---

## Sections
- [Overview](#overview)
- [Execution Lifecycle & Architecture](#execution-lifecycle--architecture)
- [Core Capabilities](#core-capabilities)
- [Retrieval & Governance Benchmarks](#retrieval--governance-benchmarks)
- [Quickstart](#quickstart)
- [MongoDB Atlas Vector Index Setup](#mongodb-atlas-vector-index-setup)
- [API Reference](#api-reference)
- [Configuration](#configuration)
- [Security & Observability](#security--observability)
- [Open-Core vs. Enterprise Edition](#open-core-vs-enterprise-edition)
- [Ecosystem Integration](#ecosystem-integration)

---

## Overview

**`zatency-graph`** is the permission-aware knowledge retrieval and grounding engine of the **[Zatency Platform](https://github.com/zatency)**. Standard vector-only RAG pipelines fail in regulated enterprises due to unauthorized document leakage, exact-identifier misses, and ungrounded hallucinations. `zatency-graph` enforces security and hybrid precision at the retrieval boundary *before* any context reaches an LLM.

Engineered for **single-tenant private VPCs (AWS, Microsoft Azure, Google Cloud)** and **physically air-gapped clusters**, `zatency-graph` propagates `tenant_id` and `allowed_roles` directly into **MongoDB Atlas `$vectorSearch`** pre-filters, fuses **Voyage AI** embeddings with BM25 lexical search and `1–3` hop BFS graph traversal via **Reciprocal Rank Fusion (`RRF, k=60`)**, and returns verifiable `[doc_id]` citations and traversed `graph_path` triples.

---

## Execution Lifecycle & Architecture

`zatency-graph` runs on default port **`:8081`**, ingesting live CDC mutations from `zatency-stream` (`:8083`) and serving RBAC-filtered, multi-hop grounded context to `zatency-flow` (`:8082`):

```mermaid
sequenceDiagram
    autonumber
    participant Caller as Client / zatency-flow (:8082)
    participant Graph as zatency-graph (:8081)
    participant Atlas as MongoDB Atlas ($vectorSearch)
    participant PropertyGraph as TenantPropertyGraph (BFS 1–3 Hops)

    Caller->>+Graph: POST /v1/retrieve (query, tenant_id, user_roles, top_k, graph_hops)
    Graph->>Graph: Constant-time auth (zgk-...) & Voyage AI query embedding
    par Pre-Filtered Hybrid Search (Index Scan Level)
        Graph->>+Atlas: $vectorSearch + BM25 (pre-filtered by tenant_id & allowed_roles)
        Atlas-->>-Graph: Authorized candidate chunks + dense/lexical scores
    and Multi-Hop Entity Graph Expansion
        Graph->>+PropertyGraph: BFS 1–3 hop traversal (filtered by tenant_id & allowed_roles)
        PropertyGraph-->>-Graph: Connected entity triples & graph_path
    end
    Graph->>Graph: Reciprocal Rank Fusion (RRF, k=60) & citation assembly
    Graph-->>-Caller: 200 OK (Grounded chunks, [doc_id] citations, graph_path, governance trace)
```

---

## Core Capabilities

- **Pre-Retrieval Document-Level RBAC:** Propagates `tenant_id` and `user_roles` directly into MongoDB Atlas `$vectorSearch` pre-filters—unauthorized documents are excluded at index scan time rather than post-filtered in application memory.
- **Hybrid RRF + Multi-Hop Property Graph:** Fuses **Voyage AI** dense embeddings (`voyage-3`, `voyage-3-large`, `voyage-3-lite`), BM25 lexical scoring, and BFS entity-graph traversal (`1–3` hops) via Reciprocal Rank Fusion (`k=60`).
- **Verifiable Inline Citations:** Every retrieved chunk includes canonical `doc_id`, `chunk_id`, `source_title`, `page`, traversed `graph_path` triples, and component relevance scores (`rrf_score`, `dense_score`, `lexical_score`).
- **Zero-Config Local Sandbox:** Boots immediately out-of-the-box with pre-seeded enterprise policy documents and deterministic local embeddings—zero external API keys required for offline CI/CD testing.
- **Hardened Container Posture:** Executes as a non-root container user (`zatency`), enforces constant-time bearer key comparison (`hmac.compare_digest`), and attaches strict security headers (`X-Content-Type-Options: nosniff`, `Cache-Control: no-store`).

---

## Retrieval & Governance Benchmarks

| Retrieval & Governance Stage | Execution Mechanism | Typical Latency | Security & Grounding Guarantee |
| :--- | :--- | :---: | :--- |
| **Pre-Retrieval ACL Pre-Filter** | Native Atlas `$vectorSearch` metadata filter | **Included in scan** | Zero unauthorized chunk leakage across roles/tenants |
| **Hybrid RRF + 2-Hop Graph Traversal** | Voyage AI + BM25 + BFS (`k=60`) | **< 18 ms (sandbox: ~1.4 ms)** | Captures both semantic concepts and exact IDs/entities |
| **Citation & Lineage Packaging** | Canonical `doc_id` + `page` + `graph_path` | **< 0.5 ms** | Auditable provenance verified by `zatency-eval` |

---

## Quickstart

### Option 1: Run with Docker (Recommended)

```bash
git clone https://github.com/zatency/zatency-graph
cd zatency-graph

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
git clone https://github.com/zatency/zatency-graph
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

All `/v1/*` endpoints support constant-time Bearer token authentication (`Authorization: Bearer zgk-...`) when `GRAPH_GATEWAY_KEY` is configured and expose Prometheus telemetry at `GET /metrics`.

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/v1/ingest` | Upserts chunked documents, `tenant_id` / `allowed_roles` ACL arrays, and entity-graph edges into the vector and graph stores. |
| `POST` | `/v1/retrieve` | Executes RBAC-pre-filtered hybrid vector + BM25 + multi-hop graph retrieval with Reciprocal Rank Fusion (`RRF`). |
| `DELETE` | `/v1/documents` | Purges all chunks and graph edges associated with a specific `(tenant_id, doc_id)` pair. |
| `GET` | `/health` | Service liveness probe and active storage mode (`mongodb_atlas` vs. `local_sandbox`). |
| `GET` | `/ready` | Readiness probe verifying backing vector and property-graph store connectivity. |
| `GET` | `/metrics` | Prometheus OpenMetrics endpoint (`zatency_graph_requests_total`, `zatency_graph_retrieval_seconds`). |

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

- **Container & Transport Hardening:** Runs as a non-root container user (`zatency`), enforces constant-time API key comparison (`hmac.compare_digest`), and injects `X-Content-Type-Options: nosniff` and `Cache-Control: no-store` on all responses.
- **Health & Readiness Probes:** Exposes `GET /health` (liveness and active storage mode) and `GET /ready` (backing store connectivity check) for Kubernetes (`EKS` / `AKS` / `GKE`).
- **Prometheus Telemetry:** Exposes `GET /metrics` (`zatency_graph_requests_total`, `zatency_graph_retrieval_seconds`) for real-time retrieval latency and governance observability.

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

> **Enterprise Deployment:** Evaluating dedicated VPC deployment, custom ontology extraction, or enterprise SLAs? [Schedule an Architecture Session](https://zatency.com/contact) or review the [System Architecture Blueprint](https://zatency.com/architecture).

---

## Ecosystem Integration

- **Real-Time CDC Synchronization:** Receives continuous `INSERT`, `UPDATE`, `DELETE`, and `ACL_SYNC` row mutations from **[`zatency-stream`](https://github.com/zatency/zatency-stream)** (`:8083`) so vector indexes and RBAC permissions stay synchronized in real time.
- **Deterministic Agent Grounding:** Queried by **[`zatency-flow`](https://github.com/zatency/zatency-flow)** (`:8082`) at every Finite State Machine step to inject verifiable `[doc_id]` citations into multi-agent workflows.
- **Automated Groundedness Evals:** Validated by **[`zatency-eval`](https://github.com/zatency/zatency-eval)** (`:8086`) against NLI groundedness and citation accuracy thresholds prior to production promotion.

---

## License

Licensed under the [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).
