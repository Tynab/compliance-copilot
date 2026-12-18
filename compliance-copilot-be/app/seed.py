import logging
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy import inspect, select, text

from .config import DEMO_PASSWORD, REINDEX_ON_STARTUP, SEED_DEMO_DATA
from .database import (
    AppUser,
    Base,
    DocumentChunk,
    KnowledgeDocument,
    Organization,
    PolicyDocument,
    SessionLocal,
    engine,
)
from .ingestion import expire_stale_documents, process_document
from .rag import index_chunks
from .security import hash_password

logger = logging.getLogger(__name__)
STARTUP_LOCK_KEY = 4_250_178_301

POLICIES = [
    {
        "id": "proc-approval",
        "title": "Procurement Approval Matrix 2026",
        "category": "approval",
        "classification": "internal",
        "allowed_departments": ["procurement", "finance", "operations"],
        "allowed_roles": ["requester", "procurement_manager", "finance_manager"],
        "content": "Ma trận phê duyệt mua sắm (mua hàng, phần mềm, dịch vụ): dưới 20 000 000 VND do Budget Owner phê duyệt. Từ 20 000 000 đến dưới 100 000 000 VND cần Procurement Manager và Budget Owner. Từ 100 000 000 VND trở lên cần thêm Finance Manager; trên 500 000 000 VND cần thêm CFO. Hợp đồng từ 12 tháng cần Legal review trước khi ký.",
    },
    {
        "id": "supplier-onboarding",
        "title": "Supplier Due Diligence Standard",
        "category": "supplier",
        "classification": "confidential",
        "allowed_departments": ["procurement", "finance"],
        "allowed_roles": ["procurement_manager", "finance_manager"],
        "content": "Nhà cung cấp mới phải hoàn tất tax ID verification, bank account validation và sanctions screening trước purchase order đầu tiên. Nhà cung cấp xử lý dữ liệu cá nhân cần DPA và đánh giá bảo mật.",
    },
    {
        "id": "software-spend",
        "title": "Software Subscription Policy",
        "category": "software",
        "classification": "internal",
        "allowed_departments": ["engineering", "operations", "finance", "procurement"],
        "allowed_roles": ["requester", "procurement_manager", "finance_manager"],
        "content": "Mọi phần mềm SaaS có dữ liệu doanh nghiệp phải được IT Security review. Hợp đồng tự gia hạn cần thông báo Procurement trước 60 ngày. Không dùng thẻ cá nhân cho subscription vượt 10 000 000 VND mỗi tháng.",
    },
    {
        "id": "travel-policy",
        "title": "Travel and Expense Policy",
        "category": "travel",
        "classification": "internal",
        "allowed_departments": ["all"],
        "allowed_roles": ["requester", "finance_manager"],
        "content": "Công tác cần quản lý trực tiếp phê duyệt trước khi đặt dịch vụ. Chi phí trên 2 000 000 VND cần hóa đơn hợp lệ. Ngoại lệ hạn mức khách sạn cần Finance approval.",
    },
]

USERS = [
    {
        "id": "u-lan",
        "organization_id": "acme-retail",
        "name": "Lan Nguyen",
        "email": "lan.procurement@acme.example",
        "department": "procurement",
        "roles": ["requester", "procurement_manager", "workspace_admin"],
    },
    {
        "id": "u-minh",
        "organization_id": "acme-retail",
        "name": "Minh Tran",
        "email": "minh.finance@acme.example",
        "department": "finance",
        "roles": ["requester", "finance_manager"],
    },
    {
        "id": "u-quang",
        "organization_id": "acme-retail",
        "name": "Quang Le",
        "email": "quang.engineering@acme.example",
        "department": "engineering",
        "roles": ["requester"],
    },
    {
        "id": "u-orion",
        "organization_id": "orion-health",
        "name": "Hoa Vo",
        "email": "hoa.finance@orion.example",
        "department": "finance",
        "roles": ["requester", "finance_manager"],
    },
]


def _migrate_legacy_columns() -> None:
    """Compatibility columns for local databases created by earlier project iterations."""
    document_columns = {
        "original_filename": "VARCHAR(255)",
        "content_type": "VARCHAR(120)",
        "file_size": "INTEGER",
        "checksum": "VARCHAR(64)",
        "storage_key": "VARCHAR(1000)",
        "status": "VARCHAR(30)",
        "status_message": "TEXT",
        "updated_at": "TIMESTAMP WITH TIME ZONE" if engine.dialect.name == "postgresql" else "TIMESTAMP",
    }
    existing_document_columns = {column["name"] for column in inspect(engine).get_columns("knowledge_documents")}
    with engine.begin() as connection:
        for name, definition in document_columns.items():
            if name not in existing_document_columns:
                connection.execute(text(f"ALTER TABLE knowledge_documents ADD COLUMN {name} {definition}"))
                if name == "status":
                    connection.execute(text("UPDATE knowledge_documents SET status = 'ready' WHERE status IS NULL"))
        existing_chunk_columns = {column["name"] for column in inspect(engine).get_columns("document_chunks")}
        if "page_number" not in existing_chunk_columns:
            connection.execute(text("ALTER TABLE document_chunks ADD COLUMN page_number INTEGER"))
        # Never remove legacy vectors automatically on application startup.
        if "embedding" in existing_chunk_columns:
            raise RuntimeError(
                "Legacy pgvector schema detected. Back up the database and apply "
                "compliance-copilot-be/migrations/003_move_vectors_to_pinecone.sql before starting the API."
            )
    if "password_hash" not in {column["name"] for column in inspect(engine).get_columns("app_users")}:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE app_users ADD COLUMN password_hash VARCHAR(255)"))


def _seed_demo_tenants(session) -> None:
    if session.scalar(select(Organization.id).where(Organization.id == "acme-retail")) is None:
        demo_hash = hash_password(DEMO_PASSWORD)
        session.add_all(
            [Organization(id="acme-retail", name="Acme Retail"), Organization(id="orion-health", name="Orion Health")]
        )
        session.add_all(
            [AppUser(**item, password_hash=demo_hash) for item in USERS if session.get(AppUser, item["id"]) is None]
        )
        session.add_all(
            [
                PolicyDocument(organization_id="acme-retail", **item)
                for item in POLICIES
                if session.get(PolicyDocument, item["id"]) is None
            ]
        )
        session.commit()
        return
    demo_ids = [item["id"] for item in USERS]
    for user in session.scalars(select(AppUser).where(AppUser.id.in_(demo_ids), AppUser.password_hash.is_(None))).all():
        user.password_hash = hash_password(DEMO_PASSWORD)
    lan = session.get(AppUser, "u-lan")
    if lan and "workspace_admin" not in lan.roles:
        lan.roles = [*lan.roles, "workspace_admin"]
    session.commit()


def _policy_documents_to_create(session) -> list[str]:
    """Adds a knowledge document for each seeded policy that has none yet, waiting to be indexed."""
    known = set(session.scalars(select(KnowledgeDocument.id).where(KnowledgeDocument.source_type == "policy")).all())
    created: list[str] = []
    for policy in session.scalars(select(PolicyDocument)).all():
        document_id = f"knowledge-{policy.id}"
        if document_id in known or policy.id.startswith(f"{policy.organization_id}-"):
            # Starter policies of self-registered organizations are added by register_account.
            continue
        document = KnowledgeDocument(
            id=document_id,
            organization_id=policy.organization_id,
            title=policy.title,
            source_type="policy",
            classification=policy.classification,
            allowed_departments=policy.allowed_departments,
            allowed_roles=policy.allowed_roles,
            created_by="system",
            created_at=datetime.now(UTC),
        )
        document.set_status("uploaded", "Chính sách mẫu, đang chờ lập chỉ mục.")
        session.add(document)
        created.append(document_id)
    session.commit()
    return created


@contextmanager
def _startup_lock():
    """Several API replicas may start together; only one creates tables and seeds at a time."""
    if engine.dialect.name != "postgresql":
        yield
        return
    with engine.connect() as connection:
        connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": STARTUP_LOCK_KEY})
        try:
            yield
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": STARTUP_LOCK_KEY})
            connection.commit()


def initialize_database() -> None:
    with _startup_lock():
        Base.metadata.create_all(engine)
        _migrate_legacy_columns()
        with SessionLocal() as session:
            if SEED_DEMO_DATA:
                _seed_demo_tenants(session)
            new_documents = _policy_documents_to_create(session)
    expire_stale_documents()
    if REINDEX_ON_STARTUP:
        # The in-memory vector store starts empty, so rebuild it from the database.
        with SessionLocal() as session:
            chunks = session.scalars(
                select(DocumentChunk)
                .join(KnowledgeDocument, KnowledgeDocument.id == DocumentChunk.document_id)
                .where(KnowledgeDocument.status == "ready")
            ).all()
        if chunks:
            logger.info("Indexing %d chunks at startup", len(chunks))
            index_chunks(list(chunks))
    # A policy that fails here is marked failed and can be reindexed from the documents page.
    for document_id in new_documents:
        process_document(document_id)
