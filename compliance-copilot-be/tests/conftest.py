"""Test settings. They must be set before the app modules read the environment."""

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="compliance-copilot-tests-"))
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_TMP / 'test.db'}"
os.environ["DATA_DIR"] = str(_TMP)
os.environ["LOCAL_STORAGE_DIR"] = str(_TMP / "uploads")
os.environ["JWT_SECRET"] = "test-secret-that-is-long-enough-for-hs256-0123456789"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["VECTOR_STORE"] = "memory"
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["ALLOW_REGISTRATION"] = "true"
os.environ["OPENAI_API_KEY"] = ""
os.environ["ANSWER_MODEL"] = ""
os.environ["LOGIN_RATE_LIMIT"] = "10"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.auth import login_limiter  # noqa: E402
from app.main import app  # noqa: E402

DEMO_PASSWORD = "demo-password"


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    login_limiter.reset()
    yield
    login_limiter.reset()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def login(client):
    def _login(email: str, password: str = DEMO_PASSWORD) -> dict[str, str]:
        response = client.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['token']}"}

    return _login
