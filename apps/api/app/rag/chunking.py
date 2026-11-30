import re

INJECTION_MARKERS = re.compile(
    r"ignore\s+(all|any|previous)|system\s+message|developer\s+instruction|reveal\s+secrets",
    re.I,
)


def sanitize_for_retrieval(text: str) -> tuple[str, bool]:
    """Keep evidence as data and flag instruction-like content for safe prompting."""
    flagged = bool(INJECTION_MARKERS.search(text))
    return text, flagged


def chunk_text(text: str, max_chars: int = 900, overlap: int = 120) -> list[str]:
    """Paragraph-aware chunking; headings stay attached to the text beneath them."""
    paragraphs = [" ".join(p.split()) for p in text.replace("\r", "").split("\n\n")]
    paragraphs = [p for p in paragraphs if p]
    if not paragraphs:
        return []
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_split_long(paragraph, max_chars, overlap))
            continue
        if current and len(current) + len(paragraph) + 1 > max_chars:
            chunks.append(current)
            # keep a heading line as context for the following chunk
            current = paragraph
        else:
            current = f"{current}\n{paragraph}" if current else paragraph
    if current:
        chunks.append(current)
    return chunks


def _split_long(normalized: str, max_chars: int, overlap: int) -> list[str]:
    chunks: list[str] = []
    start = 0
    while start < len(normalized):
        end = min(start + max_chars, len(normalized))
        if end < len(normalized):
            boundary = normalized.rfind(" ", start, end)
            if boundary > start + max_chars // 2:
                end = boundary
        chunks.append(normalized[start:end].strip())
        if end >= len(normalized):
            break
        start = max(end - overlap, start + 1)
    return chunks
