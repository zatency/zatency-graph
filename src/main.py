import time
import uuid

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pymongo.errors import PyMongoError

from .auth import verify_gateway_auth
from .config import settings
from .engine import EnterpriseGraphRagEngine
from .models import DeleteRequest, IngestRequest, RetrieveRequest, RetrieveResponse

app = FastAPI(
    title="Zatency Graph",
    version=settings.version,
    description="Enterprise Permission-Aware Hybrid Graph RAG Engine powered by MongoDB Atlas Vector Search & Voyage AI.",
)

engine = EnterpriseGraphRagEngine()

REQUESTS_TOTAL = Counter(
    "zatency_graph_requests_total", "Total Graph RAG API requests", ["endpoint", "status"]
)
RETRIEVAL_LATENCY = Histogram(
    "zatency_graph_retrieval_seconds", "End-to-end Hybrid Graph RAG retrieval latency"
)


@app.middleware("http")
async def security_and_tracing_middleware(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or f"zg-{uuid.uuid4().hex[:12]}"
    t0 = time.perf_counter()
    response: Response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    response.headers["X-Request-ID"] = req_id
    response.headers["X-Response-Time-Ms"] = str(elapsed_ms)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.version,
        "storage_mode": "mongodb_atlas" if engine.store.is_atlas_live else "local_sandbox",
    }


@app.get("/ready")
async def readiness() -> dict:
    try:
        engine.store.ping()
        return {"status": "ready", "mongodb_atlas": engine.store.is_atlas_live}
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Backing store unavailable: {exc}",
        ) from exc


@app.get("/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/v1/ingest", dependencies=[Depends(verify_gateway_auth)])
async def ingest_documents(payload: IngestRequest) -> dict:
    count = await engine.ingest(payload.documents)
    REQUESTS_TOTAL.labels(endpoint="/v1/ingest", status="200").inc()
    return {"status": "indexed", "chunks_upserted": count}


@app.delete("/v1/documents", dependencies=[Depends(verify_gateway_auth)])
async def delete_document(payload: DeleteRequest) -> dict:
    deleted = engine.delete_document(payload.tenant_id, payload.doc_id)
    REQUESTS_TOTAL.labels(endpoint="/v1/documents", status="200").inc()
    return {"status": "deleted", "chunks_removed": deleted}


@app.post(
    "/v1/retrieve",
    response_model=RetrieveResponse,
    dependencies=[Depends(verify_gateway_auth)],
)
async def retrieve_context(payload: RetrieveRequest, request: Request) -> RetrieveResponse:
    req_id = request.headers.get("X-Request-ID") or f"zg-{uuid.uuid4().hex[:12]}"
    with RETRIEVAL_LATENCY.time():
        result = await engine.retrieve(payload, request_id=req_id)
    REQUESTS_TOTAL.labels(endpoint="/v1/retrieve", status="200").inc()
    return result
