"""Render every Markdown document in apps/api/seed_data/knowledge/manifest.yaml to a PDF.

Usage (from the repository root):  python scripts/build_company_docs.py [--only NAME]

Needs: pandoc, google-chrome (headless), Noto Sans and Noto Sans Arabic fonts, and the Python packages
pyyaml, reportlab, pypdf and python-bidi. Each PDF is laid out from HTML (so Arabic is shaped and right to
left) and then gets an invisible text layer holding the Arabic text, because extraction of shaped Arabic
otherwise returns reversed presentation forms that cannot be searched.
"""

from __future__ import annotations

import argparse
import html
import io
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml
from bidi.algorithm import get_display
from pypdf import PdfReader, PdfWriter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

KNOWLEDGE = Path(__file__).resolve().parents[1] / "apps" / "api" / "seed_data" / "knowledge"
ARABIC = re.compile(r"[\u0600-\u06FF]")
FONT_DIR = Path("/usr/share/fonts/truetype/noto")
CSS = """
@page { size: A4; margin: 16mm; }
body { font-variant-ligatures: none; font-feature-settings: 'liga' 0, 'clig' 0; font-family: 'Noto Sans', 'Noto Sans Arabic', sans-serif; font-size: 10.5pt; line-height: 1.45; color: #1b1f24; }
h1 { font-size: 20pt; color: #0b3d63; border-bottom: 3px solid #0b3d63; padding-bottom: 6px; }
h2 { font-size: 14pt; color: #0b3d63; margin-top: 18px; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 9.5pt; page-break-inside: auto; }
tr { page-break-inside: avoid; }
th { background: #0b3d63; color: white; text-align: left; padding: 4px 6px; }
td { border: 1px solid #c9d3dc; padding: 4px 6px; vertical-align: top; }
tr:nth-child(even) td { background: #f3f7fa; }
.rtl { direction: rtl; text-align: right; font-family: 'Noto Sans Arabic', 'Noto Sans', sans-serif; }
.meta { color: #5b6773; font-size: 9pt; margin-bottom: 10px; }
"""


def mark_rtl(page: str) -> str:
    def repl(match: re.Match[str]) -> str:
        tag, attrs, body = match.group(1), match.group(2), match.group(3)
        text = re.sub(r"<[^>]+>", "", body)
        letters = [c for c in text if c.isalpha()]
        if letters and sum(1 for c in letters if ARABIC.match(c)) / len(letters) > 0.4:
            return f'<{tag}{attrs} dir="rtl" class="rtl">{body}</{tag}>'
        return match.group(0)

    return re.sub(r"<(p|li|h[1-6]|td|th)([^>]*)>(.*?)</\1>", repl, page, flags=re.S)


def render(entry: dict, out: Path) -> None:
    source = KNOWLEDGE / entry["source"]
    body = subprocess.run(
        ["pandoc", "-f", "markdown-smart", "-t", "html"],
        input=source.read_text(encoding="utf-8"),
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    meta = f"Nexus Retail | {entry['scope']} | version {entry['version']} | EGP"
    page = (
        f"<html><head><meta charset='utf-8'><style>{CSS}</style></head><body>"
        f"<div class='meta'>{html.escape(meta)}</div>{mark_rtl(body)}</body></html>"
    )
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "doc.html"
        raw = Path(tmp) / "doc.pdf"
        src.write_text(page, encoding="utf-8")
        subprocess.run(
            [
                "google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu",
                "--no-pdf-header-footer", f"--print-to-pdf={raw}", src.as_uri(),
            ],
            check=True,
            capture_output=True,
        )
        add_text_layer(raw, source.read_text(encoding="utf-8"), out)


def add_text_layer(raw: Path, markdown: str, out: Path) -> None:
    lines = []
    for line in markdown.splitlines():
        if ARABIC.search(line):
            line = re.sub(r"^[#>\-\*\s|]+", "", line).replace("|", " ").replace("**", "")
            words = line.strip().split()
            # short chunks keep word order close to the original after extraction
            for start in range(0, len(words), 6):
                lines.append(" ".join(words[start : start + 6]))
    reader = PdfReader(str(raw))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    if lines:
        if "NotoSansArabicText" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(
                TTFont("NotoSansArabicText", str(FONT_DIR / "NotoSansArabic-Regular.ttf"))
            )
        buf = io.BytesIO()
        pdf = canvas.Canvas(buf, pagesize=(595, 842))
        text = pdf.beginText(20, 830)
        text.setFont("NotoSansArabicText", 1)
        text.setTextRenderMode(3)  # invisible: a search layer, not drawn
        for line in lines:
            # PDF text is stored in visual order; extractors reverse right-to-left runs back
            text.textLine(get_display(line, base_dir="R"))
        pdf.drawText(text)
        pdf.save()
        buf.seek(0)
        writer.pages[0].merge_page(PdfReader(buf).pages[0])
    writer.add_metadata({"/Title": "Nexus Retail document"})
    with out.open("wb") as handle:
        writer.write(handle)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="build one document by source name, e.g. faqs")
    args = parser.parse_args()
    manifest = yaml.safe_load((KNOWLEDGE / "manifest.yaml").read_text(encoding="utf-8"))
    built = 0
    for entry in manifest["documents"]:
        if args.only and args.only not in entry["source"]:
            continue
        out = KNOWLEDGE / entry["file"]
        render(entry, out)
        built += 1
        print(f"built {entry['file']}")
    print(f"{built} PDFs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
