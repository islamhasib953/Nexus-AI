from io import BytesIO
from pathlib import Path


def extract_text(filename: str, content: bytes) -> tuple[str, str]:
    suffix = Path(filename).suffix.lower()
    if suffix in {".txt", ".md", ".markdown"}:
        return content.decode("utf-8"), "markdown" if suffix != ".txt" else "text"
    if suffix == ".pdf":
        from pypdf import PdfReader

        text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(content)).pages)
        if not text.strip():
            raise ValueError("The PDF does not contain extractable text.")
        return text, "upload"
    if suffix == ".docx":
        from docx import Document as WordDocument

        text = "\n".join(p.text for p in WordDocument(BytesIO(content)).paragraphs)
        if not text.strip():
            raise ValueError("The DOCX does not contain readable text.")
        return text, "upload"
    raise ValueError("Supported files are TXT, Markdown, PDF, and DOCX.")
