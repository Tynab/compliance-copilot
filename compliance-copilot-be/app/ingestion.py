import logging
import uuid

from sqlalchemy import delete

from .database import DocumentChunk, KnowledgeDocument, SessionLocal
from .extractor import extract_text
from .rag import chunk_text, index_chunks
from .storage import get_storage
from .vector_store import get_vector_store, namespace_for

logger = logging.getLogger(__name__)


class IngestionError(ValueError):
    """An error whose message is safe to show to the workspace admin."""


def _set_status(document_id: str, status: str, message: str) -> None:
    with SessionLocal() as session:
        document = session.get(KnowledgeDocument, document_id)
        if document:
            document.status = status
            document.status_message = message
            session.commit()


def remove_document_index(document_id: str, organization_id: str) -> None:
    """Drops a document's chunks from the database and its vectors from the vector store."""
    with SessionLocal() as session:
        session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        session.commit()
    get_vector_store().delete_document(namespace_for(organization_id), document_id)


def process_document(document_id: str) -> None:
    """Worker entrypoint. Move this call to SQS/ECS worker in production."""
    with SessionLocal() as session:
        document = session.get(KnowledgeDocument, document_id)
        if not document or not document.storage_key:
            return
        document.status = "processing"
        document.status_message = "Đang trích xuất, chia đoạn và lập chỉ mục bảo mật."
        session.commit()
        storage_key, filename, organization_id = (
            document.storage_key,
            document.original_filename,
            document.organization_id,
        )

    try:
        try:
            pages = extract_text(get_storage().download(storage_key), filename or "document.txt")
        except ValueError as error:
            raise IngestionError(str(error)) from error
        except Exception as error:
            raise IngestionError("Không đọc được tệp. Tệp có thể bị hỏng hoặc có mật khẩu.") from error
        chunks = [(part, page.page_number) for page in pages for part in chunk_text(page.text)]
        if not chunks:
            raise IngestionError("Không trích xuất được nội dung text. Tài liệu scan cần OCR trước khi tải lên.")
        remove_document_index(document_id, organization_id)
        indexed_chunks = []
        with SessionLocal() as session:
            document = session.get(KnowledgeDocument, document_id)
            if not document:
                return
            for position, (content, page_number) in enumerate(chunks):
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
                indexed_chunks.append(chunk)
                session.add(chunk)
            session.commit()
        index_chunks(indexed_chunks)
        _set_status(document_id, "ready", f"Đã lập chỉ mục {len(chunks)} đoạn.")
    except Exception as error:
        if isinstance(error, IngestionError):
            message = str(error)
        else:
            logger.exception("Indexing failed for document %s", document_id)
            message = "Lập chỉ mục thất bại do lỗi hệ thống. Xem log máy chủ rồi tải lại tài liệu."
        try:
            remove_document_index(document_id, organization_id)
        except Exception:
            logger.exception("Could not clean up chunks for document %s", document_id)
        _set_status(document_id, "failed", message[:900])
