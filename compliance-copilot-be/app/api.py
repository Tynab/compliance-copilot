import hashlib
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import select

from .auth import login_with_password, register_account, require_admin, user_from_request
from .config import ALLOW_REGISTRATION, MAX_UPLOAD_SIZE_MB, S3_BUCKET, STORAGE_BACKEND
from .database import KnowledgeDocument, PolicyDocument, SessionLocal, database_is_reachable
from .extractor import SUPPORTED_EXTENSIONS
from .ingestion import process_document, remove_document_index
from .rag import ingest_text, is_permitted
from .schemas import (
    AskRequest,
    AuditView,
    DocumentView,
    IngestRequest,
    LoginRequest,
    RegisterRequest,
    SecureAnswer,
    SpendCheckRequest,
    SpendCheckResult,
    TokenBody,
    normalize_acl_names,
)
from .services import answer_question, evaluate_spend, recent_audits, record_audit
from .storage import get_storage

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
UPLOAD_READ_CHUNK = 1024 * 1024


def _client_key(request: Request) -> str:
    return request.client.host if request.client else ""


@router.get("/health")
def health():
    if not database_is_reachable():
        return JSONResponse({"status": "degraded", "database": "unreachable"}, status_code=503)
    return {"status": "ok", "service": "compliance-copilot", "database": "ok"}


@router.get("/config")
def public_config():
    """Settings the sign-in pages need before a user exists."""
    return {"allow_registration": ALLOW_REGISTRATION, "max_upload_size_mb": MAX_UPLOAD_SIZE_MB}


@router.post("/auth/login")
def password_login(payload: LoginRequest, request: Request):
    token, user = login_with_password(payload.email, payload.password, _client_key(request))
    return {"token": token, "user": user}


@router.post("/auth/register", status_code=201)
def register(payload: RegisterRequest):
    token, user = register_account(payload)
    return {"token": token, "user": user}


@router.get("/auth/me")
def me(authorization: str = Header(default="")):
    return {"user": user_from_request(authorization)}


@router.post("/knowledge/ask", response_model=SecureAnswer)
def ask_knowledge(payload: AskRequest, authorization: str = Header(default="")):
    return answer_question(user_from_request(authorization, payload.token), payload.question)


@router.post("/admin/knowledge/ingest", status_code=201)
def ingest_knowledge(payload: IngestRequest, authorization: str = Header(default="")):
    user = user_from_request(authorization, payload.token)
    require_admin(user, "Chỉ workspace admin được nạp tri thức")
    try:
        document_id = ingest_text(
            user,
            payload.title,
            payload.content,
            payload.classification,
            payload.allowed_departments,
            payload.allowed_roles,
        )
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except Exception as error:
        logger.exception("Text ingestion failed")
        raise HTTPException(502, "Không thể lập chỉ mục tài liệu lúc này.") from error
    record_audit(user, "knowledge_ingest", payload.title, "indexed")
    return {"document_id": document_id, "status": "ready"}


def _document_view(document: KnowledgeDocument, admin: bool) -> DocumentView:
    return DocumentView(
        id=document.id,
        title=document.title,
        original_filename=document.original_filename,
        source_type=document.source_type,
        classification=document.classification,
        status=document.status,
        created_at=document.created_at,
        status_message=document.status_message if admin else None,
        allowed_departments=list(document.allowed_departments or []) if admin else None,
        allowed_roles=list(document.allowed_roles or []) if admin else None,
    )


@router.get("/documents", response_model=list[DocumentView])
def list_documents(authorization: str = Header(default="")):
    user = user_from_request(authorization)
    admin = "workspace_admin" in user.roles
    with SessionLocal() as session:
        documents = session.scalars(
            select(KnowledgeDocument)
            .where(KnowledgeDocument.organization_id == user.organization_id)
            .order_by(KnowledgeDocument.created_at.desc(), KnowledgeDocument.id)
        ).all()
    return [
        _document_view(doc, admin) for doc in documents if is_permitted(user, doc) and (admin or doc.status == "ready")
    ]


@router.get("/documents/{document_id}", response_model=DocumentView)
def get_document(document_id: str, authorization: str = Header(default="")):
    user = user_from_request(authorization)
    admin = "workspace_admin" in user.roles
    with SessionLocal() as session:
        document = session.get(KnowledgeDocument, document_id)
    # Same answer for "missing" and "not yours", so ids of other tenants leak nothing.
    if not document or not is_permitted(user, document) or (not admin and document.status != "ready"):
        raise HTTPException(404, "Không tìm thấy tài liệu")
    return _document_view(document, admin)


async def _read_limited(file: UploadFile, limit: int) -> bytes:
    data = bytearray()
    while chunk := await file.read(UPLOAD_READ_CHUNK):
        data.extend(chunk)
        if len(data) > limit:
            raise HTTPException(413, f"Tệp vượt quá {MAX_UPLOAD_SIZE_MB} MB.")
    return bytes(data)


def _form_list(value: str, field: str) -> list[str]:
    try:
        return normalize_acl_names(value.split(","), field)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.post("/admin/documents", status_code=202)
async def upload_document(
    background_tasks: BackgroundTasks,
    authorization: str = Header(default=""),
    token: str | None = Form(default=None),
    title: str = Form(...),
    classification: str = Form("internal"),
    allowed_departments: str = Form("operations"),
    allowed_roles: str = Form("requester"),
    file: UploadFile = File(...),
):
    user = user_from_request(authorization, token)
    require_admin(user, "Chỉ workspace admin được tải tài liệu")
    title = title.strip()
    if not 3 <= len(title) <= 255:
        raise HTTPException(422, "Tiêu đề cần từ 3 đến 255 ký tự.")
    if classification not in {"internal", "confidential"}:
        raise HTTPException(422, "Phân loại chỉ nhận internal hoặc confidential.")
    departments = _form_list(allowed_departments, "allowed_departments")
    roles = _form_list(allowed_roles, "allowed_roles")
    filename = Path((file.filename or "").replace("\\", "/")).name.strip()
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(415, "Chỉ hỗ trợ PDF có text, DOCX và TXT.")
    if STORAGE_BACKEND == "s3" and not S3_BUCKET:
        raise HTTPException(503, "S3_BUCKET chưa được cấu hình cho môi trường này.")
    content = await _read_limited(file, MAX_UPLOAD_SIZE_MB * 1024 * 1024)
    if not content:
        raise HTTPException(422, "Tệp trống.")
    filename = filename[:200] or f"document{extension}"
    document_id = f"doc-{uuid.uuid4().hex[:16]}"
    storage_key = f"tenants/{user.organization_id}/documents/{document_id}/original/{filename}"
    content_type = (file.content_type or "application/octet-stream")[:120]
    storage = get_storage()
    try:
        storage.upload(storage_key, content, content_type)
    except Exception as error:
        logger.exception("Storage upload failed")
        raise HTTPException(502, "Không lưu được tệp vào kho lưu trữ.") from error
    document = KnowledgeDocument(
        id=document_id,
        organization_id=user.organization_id,
        title=title,
        source_type="file",
        classification=classification,
        allowed_departments=departments,
        allowed_roles=roles,
        created_by=user.id,
        original_filename=filename,
        content_type=content_type,
        file_size=len(content),
        checksum=hashlib.sha256(content).hexdigest(),
        storage_key=storage_key,
        status="uploaded",
        status_message="Tệp đã được lưu, đang chờ lập chỉ mục bảo mật.",
        created_at=datetime.now(UTC),
    )
    try:
        with SessionLocal() as session:
            session.add(document)
            session.commit()
    except Exception:
        storage.delete(storage_key)
        raise
    record_audit(user, "document_upload", f"{document_id}:{filename}", "accepted")
    background_tasks.add_task(process_document, document_id)
    return {"document_id": document_id, "status": "uploaded"}


@router.post("/admin/documents/{document_id}/reindex", status_code=202)
def reindex_document(document_id: str, background_tasks: BackgroundTasks, authorization: str = Header(default="")):
    user = user_from_request(authorization)
    require_admin(user, "Chỉ workspace admin được lập chỉ mục lại")
    with SessionLocal() as session:
        document = session.get(KnowledgeDocument, document_id)
        if not document or document.organization_id != user.organization_id:
            raise HTTPException(404, "Không tìm thấy tài liệu")
        if not document.storage_key:
            raise HTTPException(409, "Tài liệu này không có tệp gốc để lập chỉ mục lại.")
        if document.status in {"uploaded", "processing"}:
            raise HTTPException(409, "Tài liệu đang được xử lý.")
        document.status = "uploaded"
        document.status_message = "Đang chờ lập chỉ mục lại."
        session.commit()
    background_tasks.add_task(process_document, document_id)
    return {"document_id": document_id, "status": "uploaded"}


@router.delete("/admin/documents/{document_id}", status_code=204)
def delete_document(document_id: str, authorization: str = Header(default="")):
    user = user_from_request(authorization)
    require_admin(user, "Chỉ workspace admin được xóa tài liệu")
    with SessionLocal() as session:
        document = session.get(KnowledgeDocument, document_id)
        if not document or document.organization_id != user.organization_id:
            raise HTTPException(404, "Không tìm thấy tài liệu")
        storage_key, title = document.storage_key, document.title
    # Vectors first: once they are gone the document can no longer be cited.
    remove_document_index(document_id, user.organization_id)
    with SessionLocal() as session:
        document = session.get(KnowledgeDocument, document_id)
        if document:
            session.delete(document)
        # Seeded policies are copied from policy_documents at startup; drop the source too,
        # or the deleted policy would come back on the next restart.
        if document_id.startswith("knowledge-"):
            policy = session.get(PolicyDocument, document_id.removeprefix("knowledge-"))
            if policy and policy.organization_id == user.organization_id:
                session.delete(policy)
        session.commit()
    if storage_key:
        try:
            get_storage().delete(storage_key)
        except Exception:
            logger.exception("Could not delete stored file for %s", document_id)
    record_audit(user, "document_delete", f"{document_id}:{title}", "deleted")


@router.post("/spend-check", response_model=SpendCheckResult)
def spend_check(payload: SpendCheckRequest, authorization: str = Header(default="")):
    user = user_from_request(authorization, payload.token)
    return {"approvals": evaluate_spend(user, payload)}


@router.get("/admin/audits", response_model=list[AuditView])
def audits(authorization: str = Header(default="")):
    user = user_from_request(authorization)
    require_admin(user, "Chỉ workspace admin được xem audit")
    return recent_audits(user)


@router.post("/admin/audits", response_model=list[AuditView], include_in_schema=False)
async def audits_legacy(request: Request, authorization: str = Header(default="")):
    """Old clients posted {token, question}; only the token is needed."""
    try:
        body = TokenBody.model_validate(await request.json())
    except (ValueError, ValidationError):
        body = TokenBody()
    user = user_from_request(authorization, body.token)
    require_admin(user, "Chỉ workspace admin được xem audit")
    return recent_audits(user)
