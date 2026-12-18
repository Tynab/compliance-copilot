import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from .config import MAX_DOCUMENT_CHARS, MAX_DOCUMENT_PAGES, MAX_DOCX_UNCOMPRESSED_MB

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt"}
TOO_LONG = "Tài liệu có quá nhiều nội dung (tối đa {limit} ký tự). Hãy tách thành nhiều tệp."


@dataclass(slots=True)
class ExtractedPage:
    text: str
    page_number: int | None


class _Budget:
    """Counts extracted characters so a small compressed file cannot expand without limit."""

    def __init__(self, limit: int) -> None:
        self.left = limit

    def take(self, text: str) -> str:
        self.left -= len(text)
        if self.left < 0:
            raise ValueError(TOO_LONG.format(limit=f"{MAX_DOCUMENT_CHARS:,}".replace(",", " ")))
        return text


def _check_docx_archive(data: bytes) -> None:
    """A DOCX is a zip: refuse archives that would inflate far beyond the upload size (zip bombs)."""
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            total = sum(item.file_size for item in archive.infolist())
    except zipfile.BadZipFile as error:
        raise ValueError("Tệp DOCX bị hỏng.") from error
    if total > MAX_DOCX_UNCOMPRESSED_MB * 1024 * 1024:
        raise ValueError(f"Tệp DOCX giải nén ra quá lớn (tối đa {MAX_DOCX_UNCOMPRESSED_MB} MB).")


def extract_text(data: bytes, filename: str) -> list[ExtractedPage]:
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError("Chỉ hỗ trợ PDF có text, DOCX và TXT. Tài liệu scan cần OCR worker riêng.")
    budget = _Budget(MAX_DOCUMENT_CHARS)
    if extension == ".pdf":
        # pypdf caps how far each compressed stream may inflate; the page and character caps
        # here bound the rest.
        from pypdf import PdfReader

        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("PDF đang có mật khẩu. Hãy bỏ mật khẩu rồi tải lại.")
        if len(reader.pages) > MAX_DOCUMENT_PAGES:
            raise ValueError(f"PDF có {len(reader.pages)} trang, vượt giới hạn {MAX_DOCUMENT_PAGES} trang.")
        return [
            ExtractedPage(budget.take((page.extract_text() or "").replace("\x00", "").strip()), index)
            for index, page in enumerate(reader.pages, start=1)
        ]
    if extension == ".docx":
        _check_docx_archive(data)
        from docx import Document

        document = Document(BytesIO(data))
        paragraphs = [budget.take(p.text.strip()) for p in document.paragraphs if p.text.strip()]
        # Policies often keep thresholds in tables, so read table cells too.
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    paragraphs.append(budget.take(" | ".join(dict.fromkeys(cells))))
        return [ExtractedPage("\n".join(paragraphs), None)]
    return [ExtractedPage(budget.take(data.decode("utf-8-sig", errors="replace").replace("\x00", "").strip()), None)]
