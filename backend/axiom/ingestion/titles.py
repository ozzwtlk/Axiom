"""Conservative book-title cleanup; never edits a PDF or calls a model."""

import re
from pathlib import Path
from statistics import median

import pymupdf

MAX_TITLE_LENGTH = 300
_LIBRARY_TAG = re.compile(r"(?<![a-z0-9])(?:z-library|z-lib|1lib)\.(?:sk|se|is|org|io|to|gs|rs|st)(?![a-z0-9])", re.I)
_GENERIC = re.compile(r"(?:untitled|document|microsoft word.*|.*\.(?:tex|docx?|indd)|"
                      r"(?:arxiv\s*[: ]\s*)?\d{4}\.\d{4,5}(?:v\d+)?)", re.I)


def clean_title(value: str) -> str:
    value = " ".join(value.split())
    marker = _LIBRARY_TAG.search(value)
    if marker:
        value = value[:marker.start()].rstrip(" _-()[]")
        # Mirrored books commonly use 'Title _Author_ _mirror...'. Do not split underscores in other titles.
        value = re.split(r"\s+_+|_+\s+", value, maxsplit=1)[0].strip()
    return value


def best_title(pdf: pymupdf.Document, filename: str) -> str:
    stem = Path(filename).stem
    candidate = clean_title((pdf.metadata or {}).get("title") or "").removesuffix(".pdf")
    if candidate and not _GENERIC.fullmatch(candidate):
        return candidate[:MAX_TITLE_LENGTH]
    fallback = clean_title(stem) or stem or "Untitled"
    if _GENERIC.fullmatch(fallback) and pdf.page_count:
        return _first_page_heading(pdf[0]) or fallback[:MAX_TITLE_LENGTH]
    return fallback[:MAX_TITLE_LENGTH]


def _first_page_heading(page: pymupdf.Page) -> str | None:
    """For opaque filenames only, use a clearly larger heading near the top of a digital title page."""
    lines = []
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]:
        for line in block.get("lines", []):
            spans = line["spans"]
            text = " ".join("".join(span["text"] for span in spans).split())
            if text:
                lines.append((text, max(s["size"] for s in spans), line["bbox"][1]))
    if not lines:
        return None
    cutoff = median(size for _, size, _ in lines) * 1.2
    headings = [(size, text) for text, size, y in lines if size >= cutoff and y < page.rect.height * 0.45
                and 3 <= len(text.split()) and len(text) <= MAX_TITLE_LENGTH and not text.lower().startswith("arxiv:")]
    return max(headings, default=(0, None))[1]
