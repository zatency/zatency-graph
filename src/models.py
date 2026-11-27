from typing import Any

from pydantic import BaseModel, Field


class GraphEdge(BaseModel):
    source: str = Field(..., min_length=1)
    relation: str = Field(..., min_length=1)
    target: str = Field(..., min_length=1)


class DocumentChunk(BaseModel):
    doc_id: str = Field(..., min_length=1, description="Canonical source document ID")
    chunk_id: str = Field(..., min_length=1, description="Unique deterministic chunk ID")
    tenant_id: str = Field(default="default", min_length=1, description="Strict tenant boundary")
    allowed_roles: list[str] = Field(
        default_factory=lambda: ["employee"],
        min_length=1,
        description="RBAC/ABAC security groups authorized to read this chunk",
    )
    source_title: str = Field(..., min_length=1)
    page: int = Field(default=1, ge=1)
    entities: list[str] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(
        default_factory=list,
        description="Typed entity relationships for multi-hop graph traversal",
    )
    text: str = Field(..., min_length=1)


class IngestRequest(BaseModel):
    documents: list[DocumentChunk] = Field(..., min_length=1, max_length=256)


class DeleteRequest(BaseModel):
    tenant_id: str = Field(..., min_length=1)
    doc_id: str = Field(..., min_length=1)


class RetrieveRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=4096)
    tenant_id: str = Field(default="default", min_length=1)
    user_roles: list[str] = Field(default_factory=lambda: ["employee"], min_length=1)
    top_k: int = Field(default=5, ge=1, le=25)
    graph_hops: int = Field(default=2, ge=0, le=3)
    dense_weight: float = Field(default=0.65, ge=0.0, le=1.0)
    lexical_weight: float = Field(default=0.35, ge=0.0, le=1.0)


class CitationResult(BaseModel):
    chunk_id: str
    doc_id: str
    source_title: str
    page: int
    rrf_score: float
    dense_score: float
    lexical_score: float
    graph_path: list[tuple[str, str, str]] = Field(default_factory=list)
    text: str


class RetrieveResponse(BaseModel):
    request_id: str
    query: str
    mode: str
    latency_ms: float
    results: list[CitationResult]
    governance: dict[str, Any] = Field(default_factory=dict)
