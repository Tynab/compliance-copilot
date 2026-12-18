"""Runtime settings, read once from environment variables."""

import os
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_JWT_SECRET = "local-development-only-change-me"


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    return int(value) if value else default


def _list(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()
IS_PRODUCTION = ENVIRONMENT == "production"
DATA_DIR = Path(os.getenv("DATA_DIR", str(BACKEND_ROOT / "data")))
DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or f"sqlite:///{DATA_DIR / 'local.db'}"
JWT_SECRET = os.getenv("JWT_SECRET", "").strip() or DEFAULT_JWT_SECRET
JWT_EXPIRE_MINUTES = _int("JWT_EXPIRE_MINUTES", 240)
CORS_ORIGINS = _list("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")

# Demo tenants with a shared, publicly documented password. Never in production.
SEED_DEMO_DATA = _bool("SEED_DEMO_DATA", not IS_PRODUCTION)
DEMO_PASSWORD = "demo-password"
ALLOW_REGISTRATION = _bool("ALLOW_REGISTRATION", True)
LOGIN_RATE_LIMIT = _int("LOGIN_RATE_LIMIT", 10)
LOGIN_RATE_WINDOW_SECONDS = _int("LOGIN_RATE_WINDOW_SECONDS", 300)

S3_REGION = os.getenv("S3_REGION", "ap-southeast-1")
S3_BUCKET = os.getenv("S3_BUCKET", "")
# Optional for local runs. Leave unset in ECS to use the task role.
AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY", "")
AWS_SESSION_TOKEN = os.getenv("AWS_SESSION_TOKEN", "")
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "s3" if IS_PRODUCTION else "local").strip().lower()
LOCAL_STORAGE_DIR = Path(os.getenv("LOCAL_STORAGE_DIR", str(DATA_DIR / "uploads")))
S3_PRESIGNED_EXPIRY_SECONDS = _int("S3_PRESIGNED_EXPIRY_SECONDS", 600)
MAX_UPLOAD_SIZE_MB = _int("MAX_UPLOAD_SIZE_MB", 25)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
EMBEDDING_DIMENSIONS = _int("EMBEDDING_DIMENSIONS", 1536)
# Optional chat model for written answers. Empty keeps answers extractive (quotes only).
ANSWER_MODEL = os.getenv("ANSWER_MODEL", "").strip()
OPENAI_TIMEOUT_SECONDS = _int("OPENAI_TIMEOUT_SECONDS", 30)
RAG_TOP_K = _int("RAG_TOP_K", 6)
CHUNK_SIZE = _int("CHUNK_SIZE", 1200)
CHUNK_OVERLAP = _int("CHUNK_OVERLAP", 150)

VECTOR_STORE = os.getenv("VECTOR_STORE", "pinecone" if IS_PRODUCTION else "memory").strip().lower()
PINECONE_API_KEY = os.getenv("PINECONE_API_KEY", "")
PINECONE_INDEX_HOST = os.getenv("PINECONE_INDEX_HOST", "")
PINECONE_INDEX_NAME = os.getenv("PINECONE_INDEX_NAME", "")
PINECONE_NAMESPACE_PREFIX = os.getenv("PINECONE_NAMESPACE_PREFIX", "tenant-")
# The in-memory store is empty after every restart, so it is rebuilt from the database.
# A persistent store (Pinecone) is only re-embedded when asked, because it costs API calls.
REINDEX_ON_STARTUP = _bool("REINDEX_ON_STARTUP", VECTOR_STORE == "memory")


def validate_settings() -> None:
    """Refuse to start with settings that are only safe on a developer machine."""
    problems: list[str] = []
    if IS_PRODUCTION:
        if JWT_SECRET == DEFAULT_JWT_SECRET or len(JWT_SECRET) < 32:
            problems.append("JWT_SECRET phải là chuỗi ngẫu nhiên dài ít nhất 32 ký tự ở production.")
        if SEED_DEMO_DATA:
            problems.append("SEED_DEMO_DATA không được bật ở production (tài khoản demo dùng mật khẩu công khai).")
        if DATABASE_URL.startswith("sqlite"):
            problems.append("Production cần PostgreSQL qua DATABASE_URL, không dùng SQLite.")
        if "*" in CORS_ORIGINS:
            problems.append("CORS_ORIGINS không được là * ở production.")
    if CHUNK_OVERLAP >= CHUNK_SIZE:
        problems.append("CHUNK_OVERLAP phải nhỏ hơn CHUNK_SIZE.")
    if MAX_UPLOAD_SIZE_MB <= 0:
        problems.append("MAX_UPLOAD_SIZE_MB phải lớn hơn 0.")
    if problems:
        raise RuntimeError(" ".join(problems))


if DATABASE_URL.startswith("sqlite"):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
