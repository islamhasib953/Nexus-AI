"""Text extraction for uploaded files (chat attachments and admin knowledge)."""

import csv
import io
import json

MAX_BYTES = 8 * 1024 * 1024
TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".json", ".log", ".tsv"}


class UnsupportedFile(ValueError):
    pass


def extract_text(filename: str, data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise UnsupportedFile("File is larger than 8 MB.")
    name = filename.lower()
    ext = name[name.rfind(".") :] if "." in name else ""
    if ext in TEXT_EXT:
        text = data.decode("utf-8", errors="replace")
        if ext == ".json":
            try:
                text = json.dumps(json.loads(text), indent=1, ensure_ascii=False)
            except ValueError:
                pass
        if ext in {".csv", ".tsv"}:
            rows = csv.reader(io.StringIO(text), delimiter="\t" if ext == ".tsv" else ",")
            text = "\n".join(" | ".join(r) for r in rows)
        return text
    if ext == ".pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(io.BytesIO(data))
            return "\n".join((page.extract_text() or "") for page in reader.pages)
        except Exception as error:
            raise UnsupportedFile("The PDF could not be read.") from error
    if ext == ".docx":
        import docx

        try:
            document = docx.Document(io.BytesIO(data))
            parts = [p.text for p in document.paragraphs]
            for table in document.tables:  # tables hold prices, zones and fees
                parts += [" | ".join(c.text.strip() for c in row.cells) for row in table.rows]
            return "\n".join(parts)
        except Exception as error:
            raise UnsupportedFile("The Word document could not be read.") from error
    raise UnsupportedFile("Supported files: PDF, DOCX, TXT, MD, CSV, JSON.")
