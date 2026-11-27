import math
import re
from collections import defaultdict, deque

from .models import DocumentChunk

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_-]+")


def tokenize(text: str) -> list[str]:
    return [m.group(0).lower() for m in _TOKEN_RE.finditer(text)]


class TenantPropertyGraph:
    """Tenant-isolated property graph + BM25 lexical scorer for Hybrid Graph-RAG."""

    def __init__(self) -> None:
        # tenant_id -> entity_lower -> list of (source, relation, target)
        self._adj: dict[str, dict[str, list[tuple[str, str, str]]]] = defaultdict(
            lambda: defaultdict(list)
        )
        # tenant_id -> chunk_id -> token frequencies
        self._doc_tf: dict[str, dict[str, dict[str, int]]] = defaultdict(dict)
        self._doc_len: dict[str, dict[str, int]] = defaultdict(dict)
        self._df: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    def index_chunks(self, chunks: list[DocumentChunk]) -> None:
        for chunk in chunks:
            t_id = chunk.tenant_id
            for edge in chunk.edges:
                triple = (edge.source, edge.relation, edge.target)
                s_key = edge.source.lower()
                t_key = edge.target.lower()
                if triple not in self._adj[t_id][s_key]:
                    self._adj[t_id][s_key].append(triple)
                if triple not in self._adj[t_id][t_key]:
                    self._adj[t_id][t_key].append(triple)

            if chunk.chunk_id in self._doc_tf[t_id]:
                for tok in self._doc_tf[t_id][chunk.chunk_id]:
                    self._df[t_id][tok] = max(0, self._df[t_id][tok] - 1)

            tokens = tokenize(f"{chunk.source_title} {' '.join(chunk.entities)} {chunk.text}")
            tf: dict[str, int] = defaultdict(int)
            for tok in tokens:
                tf[tok] += 1
            for tok in tf:
                self._df[t_id][tok] += 1

            self._doc_tf[t_id][chunk.chunk_id] = dict(tf)
            self._doc_len[t_id][chunk.chunk_id] = len(tokens)

    def remove_doc_chunks(self, tenant_id: str, chunk_ids: list[str]) -> None:
        for cid in chunk_ids:
            tf = self._doc_tf[tenant_id].pop(cid, None)
            self._doc_len[tenant_id].pop(cid, None)
            if tf:
                for tok in tf:
                    self._df[tenant_id][tok] = max(0, self._df[tenant_id][tok] - 1)

    def expand_entities(
        self, tenant_id: str, seed_terms: set[str], max_hops: int = 2
    ) -> tuple[set[str], list[tuple[str, str, str]]]:
        """BFS multi-hop traversal discovering connected entities within a single tenant."""
        if max_hops <= 0 or tenant_id not in self._adj:
            return set(seed_terms), []

        visited: set[str] = set(seed_terms)
        discovered_edges: list[tuple[str, str, str]] = []
        queue = deque((term, 0) for term in seed_terms)

        while queue:
            curr, depth = queue.popleft()
            if depth >= max_hops:
                continue
            for edge in self._adj[tenant_id].get(curr, []):
                if edge not in discovered_edges:
                    discovered_edges.append(edge)
                for endpoint in (edge[0].lower(), edge[2].lower()):
                    if endpoint not in visited:
                        visited.add(endpoint)
                        queue.append((endpoint, depth + 1))

        return visited, discovered_edges[:12]

    def bm25_scores(
        self, tenant_id: str, query: str, candidate_chunk_ids: list[str], k1: float = 1.5, b: float = 0.75
    ) -> dict[str, float]:
        if not candidate_chunk_ids or tenant_id not in self._doc_tf:
            return {}

        q_tokens = tokenize(query)
        n_docs = max(len(self._doc_tf[tenant_id]), 1)
        avg_dl = (
            sum(self._doc_len[tenant_id].values()) / n_docs
            if self._doc_len[tenant_id]
            else 1.0
        )

        scores: dict[str, float] = {}
        for cid in candidate_chunk_ids:
            tf_map = self._doc_tf[tenant_id].get(cid, {})
            dl = self._doc_len[tenant_id].get(cid, 1)
            score = 0.0
            for tok in q_tokens:
                freq = tf_map.get(tok, 0)
                if freq == 0:
                    continue
                df = self._df[tenant_id].get(tok, 0)
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                denom = freq + k1 * (1.0 - b + b * (dl / max(avg_dl, 1.0)))
                score += idf * ((freq * (k1 + 1.0)) / denom)
            scores[cid] = round(score, 4)
        return scores
