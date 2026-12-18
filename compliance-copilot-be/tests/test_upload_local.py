import io

import pytest
from sqlalchemy import func, select

from app import api, storage
from app.database import DocumentChunk, KnowledgeDocument, SessionLocal


@pytest.fixture
def local_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "LOCAL_STORAGE_DIR", tmp_path)
    storage.get_storage.cache_clear()
    yield tmp_path
    storage.get_storage.cache_clear()


def _upload(client, headers, **overrides):
    data = {
        "title": "Notebook policy",
        "classification": "internal",
        "allowed_departments": "procurement",
        "allowed_roles": "procurement_manager",
    }
    files = {
        "file": overrides.pop(
            "file",
            (
                "policy.txt",
                b"Notebook approval requires an equipment manager and the unique code MONSOON421.",
                "text/plain",
            ),
        )
    }
    data.update(overrides)
    return client.post("/api/admin/documents", headers=headers, data=data, files=files)


def test_upload_and_retrieve_document_locally(client, login, local_storage):
    headers = login("lan.procurement@acme.example")
    result = _upload(client, headers)
    assert result.status_code == 202, result.text
    document_id = result.json()["document_id"]
    with SessionLocal() as session:
        document = session.get(KnowledgeDocument, document_id)
        assert document.status == "ready", document.status_message
    listing = client.get("/api/documents", headers=headers)
    assert any(
        item["id"] == document_id and item["original_filename"] == "policy.txt" and item["status"] == "ready"
        for item in listing.json()
    )
    answer = client.post("/api/knowledge/ask", headers=headers, json={"question": "MONSOON421"})
    assert any(item["document_id"] == document_id for item in answer.json()["citations"])

    with SessionLocal() as session:
        session.get(KnowledgeDocument, document_id).status = "failed"
        session.commit()
    answer = client.post("/api/knowledge/ask", headers=headers, json={"question": "MONSOON421"})
    assert not any(item["document_id"] == document_id for item in answer.json()["citations"])

    # Re-indexing brings it back; deleting removes it everywhere.
    assert client.post(f"/api/admin/documents/{document_id}/reindex", headers=headers).status_code == 202
    answer = client.post("/api/knowledge/ask", headers=headers, json={"question": "MONSOON421"})
    assert any(item["document_id"] == document_id for item in answer.json()["citations"])
    assert client.delete(f"/api/admin/documents/{document_id}", headers=headers).status_code == 204
    with SessionLocal() as session:
        assert session.get(KnowledgeDocument, document_id) is None
        assert (
            session.scalar(
                select(func.count()).select_from(DocumentChunk).where(DocumentChunk.document_id == document_id)
            )
            == 0
        )
    assert not list(local_storage.rglob("policy.txt"))
    answer = client.post("/api/knowledge/ask", headers=headers, json={"question": "MONSOON421"})
    assert not any(item["document_id"] == document_id for item in answer.json()["citations"])


def test_upload_needs_the_authorization_header(client, login, local_storage):
    # The token is checked before the body is read, so a token inside the form no longer counts.
    token = login("lan.procurement@acme.example")["Authorization"].removeprefix("Bearer ")
    assert _upload(client, {}, token=token).status_code == 401
    assert _upload(client, {"Authorization": "Bearer not-a-jwt"}).status_code == 401


@pytest.mark.parametrize(
    "overrides,status",
    [
        ({"classification": "top-secret"}, 422),
        ({"title": "  "}, 422),
        ({"allowed_roles": " , "}, 422),
        ({"allowed_departments": "Finance<script>"}, 422),
        ({"file": ("policy.exe", b"MZ", "application/octet-stream")}, 415),
        ({"file": ("empty.txt", b"", "text/plain")}, 422),
    ],
)
def test_upload_validation(client, login, local_storage, overrides, status):
    assert _upload(client, login("lan.procurement@acme.example"), **overrides).status_code == status


def test_upload_size_limit(client, login, local_storage, monkeypatch):
    monkeypatch.setattr(api, "MAX_UPLOAD_SIZE_MB", 1)
    big = ("big.txt", io.BytesIO(b"a " * (600 * 1024)), "text/plain")
    assert _upload(client, login("lan.procurement@acme.example"), file=big).status_code == 413


def test_members_cannot_manage_documents(client, login, local_storage):
    member = login("quang.engineering@acme.example")
    assert _upload(client, member).status_code == 403
    assert client.delete("/api/admin/documents/knowledge-travel-policy", headers=member).status_code == 403
    assert client.post("/api/admin/documents/knowledge-travel-policy/reindex", headers=member).status_code == 403


def test_admin_cannot_touch_other_tenant_documents(client, login):
    other_admin_headers = login("lan.procurement@acme.example")
    with SessionLocal() as session:
        orion = session.scalar(select(KnowledgeDocument.id).where(KnowledgeDocument.organization_id == "orion-health"))
    if orion:
        assert client.delete(f"/api/admin/documents/{orion}", headers=other_admin_headers).status_code == 404
    assert client.delete("/api/admin/documents/doc-does-not-exist", headers=other_admin_headers).status_code == 404


def test_unreadable_file_is_marked_failed_with_a_safe_message(client, login, local_storage):
    headers = login("lan.procurement@acme.example")
    result = _upload(client, headers, file=("broken.pdf", b"%PDF-1.4 this is not really a pdf", "application/pdf"))
    assert result.status_code == 202
    with SessionLocal() as session:
        document = session.get(KnowledgeDocument, result.json()["document_id"])
        assert document.status == "failed"
        assert "Traceback" not in (document.status_message or "")
        assert document.status_message


def test_text_ingest_endpoint(client, login):
    headers = login("lan.procurement@acme.example")
    response = client.post(
        "/api/admin/knowledge/ingest",
        headers=headers,
        json={
            "title": "Quy định quà tặng",
            "content": "Nhân viên không nhận quà tặng từ nhà cung cấp có giá trị trên 500 000 VND. Mã tra cứu GIFTRULE77.",
            "classification": "internal",
            "allowed_departments": ["all"],
            "allowed_roles": ["requester"],
        },
    )
    assert response.status_code == 201, response.text
    member = login("quang.engineering@acme.example")
    answer = client.post("/api/knowledge/ask", headers=member, json={"question": "GIFTRULE77 quà tặng"})
    assert any(item["document_id"] == response.json()["document_id"] for item in answer.json()["citations"])
