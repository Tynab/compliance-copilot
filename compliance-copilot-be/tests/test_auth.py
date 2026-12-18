from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest

from app import auth, config
from app.security import hash_password, verify_password


def test_seed_user_can_login_with_password(client):
    response = client.post(
        "/api/auth/login",
        json={"email": " Lan.Procurement@ACME.example ", "password": "demo-password"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["organization_id"] == "acme-retail"
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "lan.procurement@acme.example"


def test_wrong_password_and_unknown_email_get_the_same_answer(client):
    wrong = client.post("/api/auth/login", json={"email": "lan.procurement@acme.example", "password": "nope-nope"})
    unknown = client.post("/api/auth/login", json={"email": "nobody@acme.example", "password": "nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_is_rate_limited_after_repeated_failures(client):
    for _ in range(config.LOGIN_RATE_LIMIT):
        assert (
            client.post(
                "/api/auth/login", json={"email": "minh.finance@acme.example", "password": "wrong-pass"}
            ).status_code
            == 401
        )
    blocked = client.post("/api/auth/login", json={"email": "minh.finance@acme.example", "password": "demo-password"})
    assert blocked.status_code == 429


def test_register_creates_isolated_workspace_admin(client):
    email = f"owner-{uuid4().hex[:8]}@newco.example"
    response = client.post(
        "/api/auth/register",
        json={
            "organization_name": "NewCo",
            "name": "Owner",
            "email": email.upper(),
            "password": "long-enough-pass",
        },
    )
    assert response.status_code == 201, response.text
    user = response.json()["user"]
    assert user["email"] == email
    assert "workspace_admin" in user["roles"]
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    documents = client.get("/api/documents", headers=headers).json()
    assert {doc["title"] for doc in documents} >= {"Procurement Approval Matrix 2026", "Travel and Expense Policy"}
    assert all(doc["status"] == "ready" for doc in documents)

    duplicate = client.post(
        "/api/auth/register",
        json={
            "organization_name": "Other",
            "name": "Someone",
            "email": email,
            "password": "long-enough-pass",
        },
    )
    assert duplicate.status_code == 409


def test_register_rejects_bad_input(client):
    response = client.post(
        "/api/auth/register",
        json={
            "organization_name": "X",
            "name": "  ",
            "email": "not-an-email",
            "password": "short",
        },
    )
    assert response.status_code == 422


def test_registration_can_be_turned_off(client, monkeypatch):
    monkeypatch.setattr(auth, "ALLOW_REGISTRATION", False)
    response = client.post(
        "/api/auth/register",
        json={
            "organization_name": "Closed",
            "name": "Owner",
            "email": "closed@example.com",
            "password": "long-enough-pass",
        },
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "make_token",
    [
        lambda: "not-a-jwt",
        lambda: jwt.encode(
            {"sub": "u-lan", "exp": datetime.now(UTC) - timedelta(minutes=1)}, config.JWT_SECRET, algorithm="HS256"
        ),
        lambda: jwt.encode(
            {"sub": "u-lan", "exp": datetime.now(UTC) + timedelta(minutes=5)},
            "another-secret-that-is-long-enough-000",
            algorithm="HS256",
        ),
        lambda: jwt.encode(
            {"sub": "u-ghost", "exp": datetime.now(UTC) + timedelta(minutes=5)}, config.JWT_SECRET, algorithm="HS256"
        ),
        lambda: jwt.encode({"sub": "u-lan"}, config.JWT_SECRET, algorithm="HS256"),
    ],
)
def test_invalid_tokens_are_rejected(client, make_token):
    response = client.get("/api/documents", headers={"Authorization": f"Bearer {make_token()}"})
    assert response.status_code == 401


def test_legacy_body_token_still_works(client, login):
    token = login("quang.engineering@acme.example")["Authorization"].removeprefix("Bearer ")
    response = client.post("/api/knowledge/ask", json={"token": token, "question": "Công tác phí"})
    assert response.status_code == 200


def test_long_passwords_hash_and_verify_like_bcrypt_4():
    password = "ă" * 60  # 120 bytes in UTF-8, past bcrypt's 72-byte limit
    hashed = hash_password(password)
    assert verify_password(password, hashed)
    # Same rule as bcrypt 4: only the first 72 bytes count.
    assert verify_password("ă" * 36 + "tail-b", hash_password("ă" * 36 + "tail-c"))
    assert not verify_password("short-b", hash_password("short-c"))
    assert not verify_password("anything", None)
    assert not verify_password("anything", "not-a-bcrypt-hash")
