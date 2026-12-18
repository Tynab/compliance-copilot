from app import services


def test_engineering_user_never_receives_procurement_only_citation(client, login):
    response = client.post(
        "/api/knowledge/ask",
        headers=login("quang.engineering@acme.example"),
        json={"question": "Quy trình thẩm định nhà cung cấp mới là gì?"},
    )
    assert response.status_code == 200
    titles = [citation["title"] for citation in response.json()["citations"]]
    assert "Supplier Due Diligence Standard" not in titles
    assert "Procurement Approval Matrix 2026" not in titles


def test_other_tenant_never_sees_acme_policies(client, login):
    response = client.post(
        "/api/knowledge/ask",
        headers=login("hoa.finance@orion.example"),
        json={"question": "Ma trận phê duyệt mua sắm CFO Legal"},
    )
    assert response.status_code == 200
    assert response.json()["citations"] == []
    assert response.json()["answer_mode"] == "none"


def test_permitted_user_gets_relevant_excerpt(client, login):
    response = client.post(
        "/api/knowledge/ask",
        headers=login("minh.finance@acme.example"),
        json={"question": "Ai cần phê duyệt khi mua trên 500 000 000 VND?"},
    )
    body = response.json()
    assert body["answer_mode"] == "extractive"
    assert body["citations"][0]["title"] == "Procurement Approval Matrix 2026"
    assert "CFO" in body["answer"]


def test_question_validation(client, login):
    headers = login("minh.finance@acme.example")
    assert client.post("/api/knowledge/ask", headers=headers, json={"question": "  a  "}).status_code == 422
    assert client.post("/api/knowledge/ask", json={"question": "Công tác phí"}).status_code == 401


def test_generated_answer_uses_only_permitted_context(client, login, monkeypatch):
    seen = {}

    def fake_generate(question, citations, contexts):
        seen["titles"] = [citation.title for citation in citations]
        seen["contexts"] = contexts
        return "Cần Budget Owner và CFO [1]."

    monkeypatch.setattr(services, "_generate_answer", fake_generate)
    response = client.post(
        "/api/knowledge/ask",
        headers=login("quang.engineering@acme.example"),
        # Touches both the supplier standard (not visible to Quang) and the software policy (visible).
        json={"question": "Nhà cung cấp phần mềm SaaS mới cần sanctions screening và IT Security review không?"},
    )
    body = response.json()
    assert body["citations"], "the permitted software policy should be cited"
    assert "Supplier Due Diligence Standard" not in seen["titles"]
    assert not any("sanctions screening" in context for context in seen["contexts"])
    assert body["answer_mode"] == "generated"
    assert body["answer"] == "Cần Budget Owner và CFO [1]."


def test_generation_failure_falls_back_to_quotes(monkeypatch):
    from app.schemas import CitationView

    monkeypatch.setattr(services, "ANSWER_MODEL", "gpt-test")
    monkeypatch.setattr(services, "OPENAI_API_KEY", "sk-test")

    class Boom:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("network down")

    import langchain_openai

    monkeypatch.setattr(langchain_openai, "ChatOpenAI", Boom)
    citation = CitationView(document_id="d", title="T", classification="internal", excerpt="x", score=0.5)
    assert services._generate_answer("q?", [citation], ["context"]) is None


def test_local_fallback_ranks_the_relevant_policy_first(client, login):
    headers = login("lan.procurement@acme.example")
    approvals = client.post(
        "/api/knowledge/ask", json={"question": "Ai phê duyệt khoản mua trên 500 triệu?"}, headers=headers
    ).json()
    assert approvals["citations"][0]["title"] == "Procurement Approval Matrix 2026"

    suppliers = client.post(
        "/api/knowledge/ask", json={"question": "Nhà cung cấp mới cần những giấy tờ gì?"}, headers=headers
    ).json()
    # Weak matches below half of the best score are dropped.
    assert [citation["title"] for citation in suppliers["citations"]] == ["Supplier Due Diligence Standard"]
