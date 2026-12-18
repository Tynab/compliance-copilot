from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt"}


@dataclass(slots=True)
class ExtractedPage:
    text: str
    page_number: int | None


def extract_text(data: bytes, filename: str) -> list[ExtractedPage]:
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError("Chỉ hỗ trợ PDF có text, DOCX và TXT. Tài liệu scan cần OCR worker riêng.")
    if extension == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("PDF đang có mật khẩu. Hãy bỏ mật khẩu rồi tải lại.")
        return [
            ExtractedPage((page.extract_text() or "").replace("\x00", "").strip(), index)
            for index, page in enumerate(reader.pages, start=1)
        ]
    if extension == ".docx":
        from docx import Document

        document = Document(BytesIO(data))
        paragraphs = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
        # Policies often keep thresholds in tables, so read table cells too.
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    paragraphs.append(" | ".join(dict.fromkeys(cells)))
        return [ExtractedPage("\n".join(paragraphs), None)]
    return [ExtractedPage(data.decode("utf-8-sig", errors="replace").replace("\x00", "").strip(), None)]
