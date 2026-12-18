"""Secure RAG: tenant and ACL constraints are applied at vector retrieval time."""

import hashlib
import itertools
import math
import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select

from .config import CHUNK_OVERLAP, CHUNK_SIZE, EMBEDDING_DIMENSIONS, IS_PRODUCTION, OPENAI_API_KEY, RAG_TOP_K
from .database import DocumentChunk, KnowledgeDocument, SessionLocal
from .embeddings import get_embeddings
from .schemas import UserView
from .vector_store import get_vector_store, metadata_for, namespace_for

EMBEDDING_DIMENSION = EMBEDDING_DIMENSIONS
TOKEN_PATTERN = re.compile(r"[\wÀ-ỹ]+")


# Vietnamese function words that would otherwise dominate the bag-of-words fallback.
_STOPWORDS = frozenset(
    "cần và có của các những trước khi được phải cho là mỗi từ đến dưới trên gì ai nào thì này một với "
    "không trong để hay hoặc bao nhiêu như thế the a an of to and or for in on is are".split()
)


def _hash_embedding(text: str) -> list[float]:
    """Deterministic bag of words and word pairs for local development without an API key.

    Vietnamese words are mostly two syllables ("phê duyệt", "phần mềm"), so adjacent pairs
    carry most of the meaning; single function words are dropped so they don't swamp the score.
    """
    tokens = TOKEN_PATTERN.findall(text.lower())
    features = [token for token in tokens if token not in _STOPWORDS]
    features += [f"{a} {b}" for a, b in itertools.pairwise(tokens) if a not in _STOPWORDS or b not in _STOPWORDS]
    vector = [0.0] * EMBEDDING_DIMENSION
    for feature in features:
        bucket = int(hashlib.sha256(feature.encode()).hexdigest(), 16) % EMBEDDING_DIMENSION
        vector[bucket] += 1.0
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


def _require_real_embeddings() -> None:
    if IS_PRODUCTION and not OPENAI_API_KEY:
        raise RuntimeError("Production không được dùng deterministic embedding fallback.")


def embed(text: str) -> list[float]:
    """Embeds a query with the approved embedding API outside the local fallback."""
    _require_real_embeddings()
    if OPENAI_API_KEY:
        return get_embeddings().query(text)
    return _hash_embedding(text)


def embed_documents(texts: list[str]) -> list[list[float]]:
    """Embeds many chunks in one API call batch instead of one call per chunk."""
    _require_real_embeddings()
    if not texts:
        return []
    if OPENAI_API_KEY:
        return get_embeddings().documents(texts)
    return [_hash_embedding(text) for text in texts]


def is_permitted(user: UserView, item: DocumentChunk | KnowledgeDocument) -> bool:
    if item.organization_id != user.organization_id:
        return False
    if "workspace_admin" in user.roles:
        return True
    departments = item.allowed_departments or []
    department_match = "all" in departments or user.department in departments
    role_match = bool(set(user.roles).intersection(item.allowed_roles or []))
    return department_match and role_match


def chunk_text(content: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Splits on paragraphs, then sentences, then words, with a small overlap between chunks."""
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    content = content.strip()
    if not content:
        return []
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=size,
        chunk_overlap=overlap,
        separators=["\n\n", "\n", ". ", "; ", ", ", " ", ""],
    )
    return [part.strip() for part in splitter.split_text(content) if part.strip()]


def best_excerpt(content: str, question: str, width: int = 420) -> str:
    """Returns the window of the chunk that holds the most question words, cut at word boundaries."""
    text = " ".join(content.split())
    if len(text) <= width:
        return text
    terms = {term for term in TOKEN_PATTERN.findall(question.lower()) if len(term) > 2}
    lowered = text.lower()
    best_start, best_hits = 0, -1
    step = max(width // 6, 40)
    for start in range(0, max(len(text) - width, 0) + step, step):
        window = lowered[start : start + width]
        hits = sum(window.count(term) for term in terms)
        if hits > best_hits:
            best_start, best_hits = start, hits
    start = min(best_start, len(text) - width)
    end = start + width
    if start > 0:
        space = text.find(" ", start)
        start = space + 1 if 0 <= space < start + 40 else start
    if end < len(text):
        space = text.rfind(" ", start, end)
        end = space if space > start + width // 2 else end
    excerpt = text[start:end].strip()
    return f"{'…' if start > 0 else ''}{excerpt}{'…' if end < len(text) else ''}"


def index_chunks(chunks: list[DocumentChunk]) -> None:
    """Upsert chunks into the tenant namespace only after their RDS records exist."""
    if not chunks:
        return
    vectors = embed_documents([chunk.content for chunk in chunks])
    by_namespace: dict[str, list[dict]] = {}
    for chunk, values in zip(chunks, vectors, strict=True):
        by_namespace.setdefault(namespace_for(chunk.organization_id), []).append(
            {
                "id": chunk.id,
                "values": values,
                "metadata": metadata_for(
                    document_id=chunk.document_id,
                    organization_id=chunk.organization_id,
                    content=chunk.content,
                    allowed_departments=chunk.allowed_departments,
                    allowed_roles=chunk.allowed_roles,
                    classification=chunk.classification,
                    position=chunk.position,
                    page_number=chunk.page_number,
                ),
            }
        )
    store = get_vector_store()
    for namespace, items in by_namespace.items():
        store.upsert(namespace, items)


def ingest_text(
    user: UserView,
    title: str,
    content: str,
    classification: str,
    departments: list[str],
    roles: list[str],
    source_type: str = "text",
) -> str:
    document_id = f"doc-{uuid.uuid4().hex[:16]}"
    parts = chunk_text(content)
    if not parts:
        raise ValueError("Nội dung tài liệu trống.")
    chunks: list[DocumentChunk] = []
    with SessionLocal() as session:
        session.add(
            KnowledgeDocument(
                id=document_id,
                organization_id=user.organization_id,
                title=title,
                source_type=source_type,
                classification=classification,
                allowed_departments=departments,
                allowed_roles=roles,
                created_by=user.id,
                created_at=datetime.now(UTC),
                status="processing",
                status_message="Đang lập chỉ mục.",
            )
        )
        for position, part in enumerate(parts):
            chunk = DocumentChunk(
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
            chunks.append(chunk)
            session.add(chunk)
        session.commit()
    try:
        index_chunks(chunks)
    except Exception:
        with SessionLocal() as session:
            session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
            document = session.get(KnowledgeDocument, document_id)
            if document:
                document.status = "failed"
                document.status_message = "Không thể lập chỉ mục tài liệu."
            session.commit()
        raise
    with SessionLocal() as session:
        document = session.get(KnowledgeDocument, document_id)
        document.status = "ready"
        document.status_message = f"Đã lập chỉ mục {len(chunks)} đoạn."
        session.commit()
    return document_id


def secure_retrieve(user: UserView, question: str, limit: int = RAG_TOP_K) -> list[tuple[DocumentChunk, float]]:
    """Pinecone namespace + metadata ACL filter precedes retrieval; RDS rechecks every match."""
    matches = get_vector_store().query(namespace_for(user.organization_id), embed(question), user, limit)
    score_by_id = {match.id: match.score for match in matches if match.score > 0}
    if not score_by_id:
        return []
    with SessionLocal() as session:
        chunks = session.scalars(
            select(DocumentChunk)
            .join(KnowledgeDocument, KnowledgeDocument.id == DocumentChunk.document_id)
            .where(DocumentChunk.id.in_(score_by_id), KnowledgeDocument.status == "ready")
        ).all()
    # RDS is authoritative: this protects against stale/tampered vector metadata too.
    permitted = [chunk for chunk in chunks if is_permitted(user, chunk)]
    return sorted(
        ((chunk, round(score_by_id[chunk.id], 3)) for chunk in permitted),
        key=lambda item: item[1],
        reverse=True,
    )
