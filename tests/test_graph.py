from fastapi.testclient import TestClient

from src.main import app

client = TestClient(app)


def test_health_and_readiness() -> None:
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["service"] == "zatency-graph"

    r = client.get("/ready")
    assert r.status_code == 200


def test_rbac_tenant_and_role_isolation() -> None:
    # 'employee' role must NOT access finance-only DOC-FIN-009
    res_emp = client.post(
        "/v1/retrieve",
        json={
            "query": "SLM TCO recurring inference spend reduction",
            "tenant_id": "default",
            "user_roles": ["employee"],
        },
    )
    assert res_emp.status_code == 200
    emp_docs = [r["doc_id"] for r in res_emp.json()["results"]]
    assert "DOC-FIN-009" not in emp_docs

    # 'finance' role MUST retrieve DOC-FIN-009 with multi-hop graph path
    res_fin = client.post(
        "/v1/retrieve",
        json={
            "query": "Zatency Forge SLM TCO",
            "tenant_id": "default",
            "user_roles": ["finance"],
            "graph_hops": 2,
        },
    )
    assert res_fin.status_code == 200
    fin_results = res_fin.json()["results"]
    fin_docs = [r["doc_id"] for r in fin_results]
    assert "DOC-FIN-009" in fin_docs
    fin_hit = next(r for r in fin_results if r["doc_id"] == "DOC-FIN-009")
    assert len(fin_hit["graph_path"]) >= 1


def test_custom_tenant_isolation() -> None:
    client.post(
        "/v1/ingest",
        json={
            "documents": [
                {
                    "doc_id": "ACME-01",
                    "chunk_id": "ACME-01-C1",
                    "tenant_id": "acme-corp",
                    "allowed_roles": ["analyst"],
                    "source_title": "Acme Confidential Merger Memo",
                    "page": 1,
                    "entities": ["Project Orion"],
                    "edges": [{"source": "Project Orion", "relation": "TARGETS", "target": "Q3 Close"}],
                    "text": "Project Orion targets Q3 Close under strict NDA.",
                }
            ]
        },
    )

    # Wrong tenant receives zero results
    wrong_tenant = client.post(
        "/v1/retrieve",
        json={
            "query": "Project Orion",
            "tenant_id": "other-corp",
            "user_roles": ["analyst"],
        },
    )
    assert wrong_tenant.json()["results"] == []

    # Authorized tenant + role retrieves exact citation
    right_tenant = client.post(
        "/v1/retrieve",
        json={
            "query": "Project Orion",
            "tenant_id": "acme-corp",
            "user_roles": ["analyst"],
        },
    )
    first_hit = next(iter(right_tenant.json()["results"]))
    assert first_hit["doc_id"] == "ACME-01"
