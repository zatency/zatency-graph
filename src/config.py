import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    app_name: str = "zatency-graph"
    version: str = "0.2.0"
    bind_host: str = os.getenv("BIND_HOST", "0.0.0.0")
    bind_port: int = int(os.getenv("BIND_PORT", "8081"))
    gateway_api_key: str = os.getenv("GRAPH_GATEWAY_KEY", "").strip()
    mongodb_uri: str = os.getenv("MONGODB_URI", "").strip()
    mongodb_db: str = os.getenv("MONGODB_DB", "zatency_graph")
    mongodb_collection: str = os.getenv("MONGODB_COLLECTION", "knowledge_chunks")
    mongodb_vector_index: str = os.getenv("MONGODB_VECTOR_INDEX", "zatency_vector_index")
    voyage_api_key: str = os.getenv("VOYAGE_API_KEY", "").strip()
    voyage_model: str = os.getenv("VOYAGE_MODEL", "voyage-3")
    max_batch_size: int = int(os.getenv("MAX_BATCH_SIZE", "64"))


settings = Settings()
