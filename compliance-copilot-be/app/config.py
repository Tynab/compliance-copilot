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


# Fail closed: an unset ENVIRONMENT means production, so a forgotten variable never falls back to
# the public JWT secret, demo accounts or in-memory storage. Local runs set ENVIRONMENT=development.
KNOWN_ENVIRONMENTS = ("development", "test", "production")
ENVIRONMENT = os.getenv("ENVIRONMENT", "").strip().lower() or "production"
IS_PRODUCTION = ENVIRONMENT not in {"development", "test"}
DATA_DIR = Path(os.getenv("DATA_DIR", str(BACKEND_ROOT / "data")))
DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or f"sqlite:///{DATA_DIR / 'local.db'}"
JWT_SECRET = os.getenv("JWT_SECRET", "").strip() or DEFAULT_JWT_SECRET
JWT_EXPIRE_MINUTES = _int("JWT_EXPIRE_MINUTES", 240)
CORS_ORIGINS = _list("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")

# Demo tenants with a shared, publicly documented password. Never in production.
SEED_DEMO_DATA = _bool("SEED_DEMO_DATA", not IS_PRODUCTION)
DEMO_PASSWORD = "demo-password"
# Self sign-up creates a new organization. Off by default in production; turn it on deliberately.
ALLOW_REGISTRATION = _bool("ALLOW_REGISTRATION", not IS_PRODUCTION)
LOGIN_RATE_LIMIT = _int("LOGIN_RATE_LIMIT", 10)
LOGIN_RATE_WINDOW_SECONDS = _int("LOGIN_RATE_WINDOW_SECONDS", 300)
# Failed logins from one address across all emails (password spraying).
LOGIN_IP_RATE_LIMIT = _int("LOGIN_IP_RATE_LIMIT", 50)
REGISTER_RATE_LIMIT = _int("REGISTER_RATE_LIMIT", 5)
REGISTER_RATE_WINDOW_SECONDS = _int("REGISTER_RATE_WINDOW_SECONDS", 3600)
# Store the text of assistant questions in the audit log. Off keeps only the question length.
AUDIT_LOG_QUESTIONS = _bool("AUDIT_LOG_QUESTIONS", True)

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
# Every other request body (JSON) is small; anything bigger is refused before it is read.
MAX_REQUEST_BODY_KB = _int("MAX_REQUEST_BODY_KB", 512)
# Caps on what one document may expand into, so a small compressed file cannot exhaust memory.
MAX_DOCUMENT_PAGES = _int("MAX_DOCUMENT_PAGES", 1000)
MAX_DOCUMENT_CHARS = _int("MAX_DOCUMENT_CHARS", 2_000_000)
MAX_DOCUMENT_CHUNKS = _int("MAX_DOCUMENT_CHUNKS", 3000)
MAX_DOCX_UNCOMPRESSED_MB = _int("MAX_DOCX_UNCOMPRESSED_MB", 100)
# A document still "processing" after this long is treated as abandoned (for example after a
# restart): it can be reindexed, and startup marks it failed.
STALE_PROCESSING_MINUTES = _int("STALE_PROCESSING_MINUTES", 30)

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
    if ENVIRONMENT not in KNOWN_ENVIRONMENTS:
        problems.append(f"ENVIRONMENT phải là một trong {', '.join(KNOWN_ENVIRONMENTS)} (đang là {ENVIRONMENT!r}).")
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
    if min(MAX_REQUEST_BODY_KB, MAX_DOCUMENT_PAGES, MAX_DOCUMENT_CHARS, MAX_DOCUMENT_CHUNKS) <= 0:
        problems.append("Các giới hạn MAX_REQUEST_BODY_KB và MAX_DOCUMENT_* phải lớn hơn 0.")
    if problems:
        raise RuntimeError(" ".join(problems))


if DATABASE_URL.startswith("sqlite"):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
