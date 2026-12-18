"""Document indexing pipeline: extract or load text, chunk it, store chunks, then embed them.

Every source goes through `process_document`, so uploaded files, typed-in text and starter
policies all end up "ready" or "failed" the same way, and any of them can be reindexed.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, or_, select, update

from .config import MAX_DOCUMENT_CHUNKS, STALE_PROCESSING_MINUTES
from .database import DocumentChunk, KnowledgeDocument, PolicyDocument, SessionLocal
from .extractor import extract_text
from .rag import chunk_text, index_chunks
from .schemas import UserView
from .storage import get_storage
from .vector_store import get_vector_store, namespace_for

logger = logging.getLogger(__name__)
IN_PROGRESS = ("uploaded", "processing")
STALE_MESSAGE = "Quá trình lập chỉ mục bị gián đoạn (máy chủ có thể đã khởi động lại). Hãy lập chỉ mục lại."


class IngestionError(ValueError):
    """An error whose message is safe to show to the workspace admin."""


def _set_status(document_id: str, status: str, message: str) -> None:
    with SessionLocal() as session:
        document = session.get(KnowledgeDocument, document_id)
        if document:
            document.set_status(status, message)
            session.commit()


def remove_vectors(document_id: str, organization_id: str) -> None:
    get_vector_store().delete_document(namespace_for(organization_id), document_id)


def remove_document_index(document_id: str, organization_id: str) -> None:
    """Drops a document's chunks from the database and its vectors from the vector store."""
    with SessionLocal() as session:
        session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        session.commit()
    remove_vectors(document_id, organization_id)


def _stale_cutoff() -> datetime:
    return datetime.now(UTC) - timedelta(minutes=STALE_PROCESSING_MINUTES)


def is_stale(document: KnowledgeDocument) -> bool:
    """True when an in-progress document has not moved for longer than a live job would take."""
    if document.status not in IN_PROGRESS:
        return False
    if document.updated_at is None:
        return True
    changed = document.updated_at if document.updated_at.tzinfo else document.updated_at.replace(tzinfo=UTC)
    return changed < _stale_cutoff()


def expire_stale_documents(organization_id: str | None = None) -> int:
    """Marks documents whose indexing job was lost (crash, restart) as failed, so they can be retried."""
    query = (
        update(KnowledgeDocument)
        .where(
            KnowledgeDocument.status.in_(IN_PROGRESS),
            or_(KnowledgeDocument.updated_at.is_(None), KnowledgeDocument.updated_at < _stale_cutoff()),
        )
        .values(status="failed", status_message=STALE_MESSAGE, updated_at=datetime.now(UTC))
    )
    if organization_id:
        query = query.where(KnowledgeDocument.organization_id == organization_id)
    with SessionLocal() as session:
        count = session.execute(query).rowcount or 0
        session.commit()
    if count:
        logger.warning("Marked %d abandoned document(s) as failed", count)
    return count


def _parts_from_source(document_id: str, storage_key: str | None, filename: str | None, source_type: str):
    """Returns (text, page) parts for file and policy sources, or None for typed-in text,
    whose chunk rows are the only copy of the text and are re-embedded as they are."""
    if storage_key:
        try:
            pages = extract_text(get_storage().download(storage_key), filename or "document.txt")
        except ValueError as error:
            raise IngestionError(str(error)) from error
        except Exception as error:
            raise IngestionError("Không đọc được tệp. Tệp có thể bị hỏng hoặc có mật khẩu.") from error
        return [(part, page.page_number) for page in pages for part in chunk_text(page.text)]
    if source_type == "policy" and document_id.startswith("knowledge-"):
        with SessionLocal() as session:
            policy = session.get(PolicyDocument, document_id.removeprefix("knowledge-"))
        if policy is None:
            raise IngestionError("Không còn nội dung gốc của chính sách này.")
        return [(part, None) for part in chunk_text(policy.content)]
    return None


def process_document(document_id: str) -> None:
    """Worker entrypoint. Runs as a background task today; move it to a queue worker to scale."""
    with SessionLocal() as session:
        document = session.get(KnowledgeDocument, document_id)
        if not document:
            return
        document.set_status("processing", "Đang trích xuất, chia đoạn và lập chỉ mục bảo mật.")
        session.commit()
        storage_key, filename, organization_id, source_type = (
            document.storage_key,
            document.original_filename,
            document.organization_id,
            document.source_type,
        )

    try:
        parts = _parts_from_source(document_id, storage_key, filename, source_type)
        if parts is None:
            with SessionLocal() as session:
                chunks = session.scalars(
                    select(DocumentChunk)
                    .where(DocumentChunk.document_id == document_id)
                    .order_by(DocumentChunk.position)
                ).all()
            if not chunks:
                raise IngestionError("Không còn nội dung của tài liệu này. Hãy nạp lại nội dung.")
            remove_vectors(document_id, organization_id)
        else:
            if not parts:
                raise IngestionError("Không trích xuất được nội dung text. Tài liệu scan cần OCR trước khi tải lên.")
            if len(parts) > MAX_DOCUMENT_CHUNKS:
                raise IngestionError(
                    f"Tài liệu quá dài ({len(parts)} đoạn, tối đa {MAX_DOCUMENT_CHUNKS}). Hãy tách thành nhiều tệp."
                )
            remove_document_index(document_id, organization_id)
            chunks = []
            with SessionLocal() as session:
                document = session.get(KnowledgeDocument, document_id)
                if not document:
                    return
                for position, (content, page_number) in enumerate(parts):
                    chunk = DocumentChunk(
                        id=f"chk-{uuid.uuid4().hex[:16]}",
                        document_id=document_id,
                        organization_id=document.organization_id,
                        position=position,
                        page_number=page_number,
                        content=content,
                        allowed_departments=document.allowed_departments,
                        allowed_roles=document.allowed_roles,
                        classification=document.classification,
                    )
                    chunks.append(chunk)
                    session.add(chunk)
                session.commit()
        index_chunks(list(chunks))
        with SessionLocal() as session:
            document = session.get(KnowledgeDocument, document_id)
            if document is None:
                # Deleted while it was being embedded: the delete ran before these vectors existed.
                remove_vectors(document_id, organization_id)
                return
            document.set_status("ready", f"Đã lập chỉ mục {len(chunks)} đoạn.")
            session.commit()
    except Exception as error:
        if isinstance(error, IngestionError):
            message = str(error)
        else:
            logger.exception("Indexing failed for document %s", document_id)
            message = "Lập chỉ mục thất bại do lỗi hệ thống. Xem log máy chủ rồi lập chỉ mục lại."
        try:
            # Chunk rows stay: they are never cited unless the document is ready, and typed-in
            # text has no other copy to reindex from.
            remove_vectors(document_id, organization_id)
        except Exception:
            logger.exception("Could not remove vectors for document %s", document_id)
        _set_status(document_id, "failed", message[:900])


def create_text_document(
    user: UserView,
    title: str,
    content: str,
    classification: str,
    departments: list[str],
    roles: list[str],
    source_type: str = "text",
) -> str:
    """Stores typed-in text as chunk rows and returns the id of a document waiting to be indexed."""
    parts = chunk_text(content)
    if not parts:
        raise ValueError("Nội dung tài liệu trống.")
    document_id = f"doc-{uuid.uuid4().hex[:16]}"
    with SessionLocal() as session:
        document = KnowledgeDocument(
            id=document_id,
            organization_id=user.organization_id,
            title=title,
            source_type=source_type,
            classification=classification,
            allowed_departments=departments,
            allowed_roles=roles,
            created_by=user.id,
            created_at=datetime.now(UTC),
        )
        document.set_status("uploaded", "Đang chờ lập chỉ mục.")
        session.add(document)
        session.add_all(
            DocumentChunk(
                id=f"chk-{uuid.uuid4().hex[:16]}",
                document_id=document_id,
                organization_id=user.organization_id,
                position=position,
                page_number=None,
                content=part,
                allowed_departments=departments,
                allowed_roles=roles,
                classification=classification,
            )
            for position, part in enumerate(parts)
        )
        session.commit()
    return document_id


def document_status(document_id: str) -> tuple[str, str | None]:
    with SessionLocal() as session:
        document = session.get(KnowledgeDocument, document_id)
    return (document.status, document.status_message) if document else ("deleted", None)
