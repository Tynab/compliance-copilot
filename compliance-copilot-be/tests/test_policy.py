import pytest

from app.policy import approval_path


def roles(amount, months):
    return [step["role"] for step in approval_path(amount, months)]


def test_high_value_long_contract_requires_cfo_and_legal():
    assert roles(600_000_000, 12) == ["Budget Owner", "Procurement Manager", "Finance Manager", "CFO", "Legal"]


@pytest.mark.parametrize(
    "amount,months,expected",
    [
        (19_999_999, 0, ["Budget Owner"]),
        (20_000_000, 0, ["Budget Owner", "Procurement Manager"]),
        (100_000_000, 11, ["Budget Owner", "Procurement Manager", "Finance Manager"]),
        # The policy says "trên 500 000 000 VND", so exactly 500M does not need the CFO.
        (500_000_000, 0, ["Budget Owner", "Procurement Manager", "Finance Manager"]),
        (500_000_001, 0, ["Budget Owner", "Procurement Manager", "Finance Manager", "CFO"]),
        (1_000_000, 12, ["Budget Owner", "Legal"]),
    ],
)
def test_thresholds_match_the_approval_matrix(amount, months, expected):
    assert roles(amount, months) == expected


def test_spend_check_endpoint_records_an_audit(client, login):
    headers = login("quang.engineering@acme.example")
    response = client.post(
        "/api/spend-check",
        headers=headers,
        json={
            "supplier": "  CloudCo  ",
            "category": "software",
            "amount_vnd": "150000000",
            "contract_months": 24,
        },
    )
    assert response.status_code == 200, response.text
    assert [step["role"] for step in response.json()["approvals"]] == [
        "Budget Owner",
        "Procurement Manager",
        "Finance Manager",
        "Legal",
    ]

    audits = client.get("/api/admin/audits", headers=login("lan.procurement@acme.example"))
    assert audits.status_code == 200
    assert any(row["action"] == "spend_check" and row["resource"] == "CloudCo" for row in audits.json())


@pytest.mark.parametrize(
    "payload",
    [
        {"supplier": "CloudCo", "category": "software", "amount_vnd": "0", "contract_months": 1},
        {"supplier": "CloudCo", "category": "software", "amount_vnd": "1000000000000", "contract_months": 1},
        {"supplier": "CloudCo", "category": "weapons", "amount_vnd": "100", "contract_months": 1},
        {"supplier": "C", "category": "software", "amount_vnd": "100", "contract_months": 1},
        {"supplier": "CloudCo", "category": "software", "amount_vnd": "100", "contract_months": 61},
    ],
)
def test_spend_check_validation(client, login, payload):
    assert client.post("/api/spend-check", headers=login("minh.finance@acme.example"), json=payload).status_code == 422


def test_audits_are_admin_only_and_tenant_scoped(client, login):
    assert client.get("/api/admin/audits", headers=login("minh.finance@acme.example")).status_code == 403
    admin = login("lan.procurement@acme.example")
    rows = client.get("/api/admin/audits", headers=admin).json()
    assert all(not row["actor_email"].endswith("@orion.example") for row in rows)
    # Old clients posted {token, question}; a token alone must work too.
    token = admin["Authorization"].removeprefix("Bearer ")
    assert client.post("/api/admin/audits", json={"token": token}).status_code == 200
    assert client.post("/api/admin/audits", json={"token": token, "question": "x"}).status_code == 200
