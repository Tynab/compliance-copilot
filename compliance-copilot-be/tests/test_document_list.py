from datetime import UTC, datetime
from uuid import uuid4

from app.database import KnowledgeDocument, SessionLocal


def test_document_list_enforces_tenant_acl_and_processing_status(client, login):
    suffix = uuid4().hex
    ids = {name: f"test-{name}-{suffix}" for name in ("allowed", "restricted", "processing", "other")}
    common = dict(source_type="file", classification="confidential", created_by="test", created_at=datetime.now(UTC))
    with SessionLocal() as session:
        session.add_all(
            [
                KnowledgeDocument(
                    id=ids["allowed"],
                    organization_id="acme-retail",
                    title="Engineering",
                    allowed_departments=["engineering"],
                    allowed_roles=["requester"],
                    status="ready",
                    **common,
                ),
                KnowledgeDocument(
                    id=ids["restricted"],
                    organization_id="acme-retail",
                    title="Finance secret",
                    allowed_departments=["finance"],
                    allowed_roles=["finance_manager"],
                    status="ready",
                    **common,
                ),
                KnowledgeDocument(
                    id=ids["processing"],
                    organization_id="acme-retail",
                    title="Processing",
                    allowed_departments=["engineering"],
                    allowed_roles=["requester"],
                    status="processing",
                    **common,
                ),
                KnowledgeDocument(
                    id=ids["other"],
                    organization_id="orion-health",
                    title="Other tenant",
                    allowed_departments=["all"],
                    allowed_roles=["requester"],
                    status="ready",
                    **common,
                ),
            ]
        )
        session.commit()
    try:
        assert client.get("/api/documents").status_code == 401
        assert client.get("/api/documents", headers={"Authorization": "Bearer invalid"}).status_code == 401

        member = login("quang.engineering@acme.example")
        documents = client.get("/api/documents", headers=member).json()
        visible = {item["id"] for item in documents}
        assert ids["allowed"] in visible
        assert not visible.intersection({ids["restricted"], ids["processing"], ids["other"]})
        # Members never see storage keys, ACLs or internal status messages.
        assert all(item.get("allowed_roles") is None and item.get("status_message") is None for item in documents)
        assert all("storage_key" not in item for item in documents)
        assert client.get(f"/api/documents/{ids['allowed']}", headers=member).status_code == 200
        for hidden in ("restricted", "processing", "other"):
            assert client.get(f"/api/documents/{ids[hidden]}", headers=member).status_code == 404

        admin = login("lan.procurement@acme.example")
        listing = client.get("/api/documents", headers=admin).json()
        visible = {item["id"] for item in listing}
        assert {ids["allowed"], ids["restricted"], ids["processing"]} <= visible
        assert ids["other"] not in visible
        assert next(item for item in listing if item["id"] == ids["restricted"])["allowed_roles"] == ["finance_manager"]

        other = client.get("/api/documents", headers=login("hoa.finance@orion.example")).json()
        assert ids["other"] in {item["id"] for item in other}
        assert ids["allowed"] not in {item["id"] for item in other}
    finally:
        with SessionLocal() as session:
            for document_id in ids.values():
                document = session.get(KnowledgeDocument, document_id)
                if document:
                    session.delete(document)
            session.commit()
