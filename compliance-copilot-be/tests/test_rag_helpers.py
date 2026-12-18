from app.rag import best_excerpt, chunk_text


def test_chunk_text_splits_long_text_with_overlap():
    paragraph = " ".join(f"word{index}" for index in range(800))
    chunks = chunk_text(paragraph, size=500, overlap=50)
    assert len(chunks) > 1
    assert all(len(chunk) <= 500 for chunk in chunks)
    assert chunks[0].split()[-1] in chunks[1]
    assert chunk_text("   ") == []
    assert chunk_text("short") == ["short"]


def test_best_excerpt_centres_on_question_terms():
    text = (
        ("Đoạn mở đầu không liên quan. " * 40)
        + "Hợp đồng từ 12 tháng cần Legal review trước khi ký."
        + (" Phần cuối." * 40)
    )
    excerpt = best_excerpt(text, "Legal review hợp đồng", width=200)
    assert "Legal review" in excerpt
    assert excerpt.startswith("…") and excerpt.endswith("…")
    assert best_excerpt("ngắn", "gì") == "ngắn"


def test_health_reports_database(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["database"] == "ok"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/config").json()["allow_registration"] is True
