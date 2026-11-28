"""
app/services/ocr.py

Document text extraction pipeline.

Handles three document classes:
  1. Digital PDFs      → pdfplumber (preserves text layer, tables)
  2. Word documents    → python-docx
  3. Images (JPG/PNG)  → pytesseract (requires Tesseract binary installed)
  4. Scanned PDFs      → detected automatically; falls back to pytesseract
                         page-by-page via pypdfium2 rendering

Tesseract binary:
  Windows: https://github.com/UB-Mannheim/tesseract/wiki
  Linux:   apt-get install tesseract-ocr
  macOS:   brew install tesseract

If Tesseract is not installed, scanned PDFs and images will return an empty
string and the document is routed to the human review queue.
"""

import io
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

# ── Optional imports — degrade gracefully if not installed ────────────────────
try:
    import pdfplumber
    _HAS_PDFPLUMBER = True
except ImportError:
    _HAS_PDFPLUMBER = False
    logger.warning("pdfplumber not installed — PDF text extraction unavailable.")

try:
    from pypdf import PdfReader
    _HAS_PYPDF = True
except ImportError:
    _HAS_PYPDF = False

try:
    import docx
    _HAS_DOCX = True
except ImportError:
    _HAS_DOCX = False
    logger.warning("python-docx not installed — DOCX extraction unavailable.")

try:
    import pytesseract
    from PIL import Image
    _HAS_TESSERACT = True
except ImportError:
    _HAS_TESSERACT = False
    logger.warning(
        "pytesseract / Pillow not installed — OCR unavailable for scanned docs."
    )

try:
    import pypdfium2 as pdfium
    _HAS_PDFIUM = True
except ImportError:
    _HAS_PDFIUM = False


# ── Minimum text threshold ────────────────────────────────────────────────────
# If a PDF yields fewer than this many characters, we treat it as scanned.
_MIN_TEXT_CHARS = 50


# ── Public entry point ────────────────────────────────────────────────────────

class ExtractionResult:
    """Result of the OCR/text extraction step."""

    def __init__(
        self,
        text: str,
        page_count: int,
        method: str,
        is_scanned: bool = False,
    ):
        self.text = text.strip()
        self.page_count = page_count
        self.method = method          # e.g. "pdfplumber", "tesseract", "python-docx"
        self.is_scanned = is_scanned
        self.char_count = len(self.text)

    def __repr__(self) -> str:
        return (
            f"<ExtractionResult method={self.method!r} "
            f"pages={self.page_count} chars={self.char_count}>"
        )


def extract_text(file_path: str, mime_type: str) -> ExtractionResult:
    """
    Main entry point. Dispatches to the correct extractor based on MIME type.

    Args:
        file_path:  Absolute path to the stored file.
        mime_type:  MIME type string (e.g. "application/pdf").

    Returns:
        ExtractionResult with the extracted text and metadata.
    """
    path = Path(file_path)

    if mime_type == "application/pdf":
        return _extract_from_pdf(path)

    if mime_type == (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ):
        return _extract_from_docx(path)

    if mime_type in ("image/jpeg", "image/png"):
        return _extract_from_image(path)

    # Unsupported — return empty (will be routed to human review)
    logger.warning("Unsupported MIME type for OCR: %s", mime_type)
    return ExtractionResult("", 0, "unsupported")


# ── PDF extraction ────────────────────────────────────────────────────────────

def _extract_from_pdf(path: Path) -> ExtractionResult:
    """
    Try pdfplumber for digital text layer.
    If the extracted text is too short, assume the PDF is scanned
    and fall back to Tesseract OCR page-by-page.
    """
    text, page_count = "", 0

    # ── Attempt 1: pdfplumber (digital text layer) ─────────────────────────
    if _HAS_PDFPLUMBER:
        try:
            with pdfplumber.open(str(path)) as pdf:
                page_count = len(pdf.pages)
                parts: list[str] = []
                for page in pdf.pages:
                    page_text = page.extract_text() or ""
                    # Also extract tables as text
                    for table in page.extract_tables():
                        for row in table:
                            parts.append(
                                " | ".join(str(cell or "").strip() for cell in row)
                            )
                    parts.append(page_text)
                text = "\n".join(parts)
        except Exception as exc:
            logger.warning("pdfplumber failed on %s: %s", path.name, exc)

    # ── Attempt 2: pypdf fallback ──────────────────────────────────────────
    if len(text) < _MIN_TEXT_CHARS and _HAS_PYPDF:
        try:
            reader = PdfReader(str(path))
            page_count = len(reader.pages)
            text = "\n".join(
                (page.extract_text() or "") for page in reader.pages
            )
        except Exception as exc:
            logger.warning("pypdf failed on %s: %s", path.name, exc)

    # ── If still too short → scanned PDF, try Tesseract ───────────────────
    if len(text) < _MIN_TEXT_CHARS:
        logger.info("%s appears to be a scanned PDF — attempting OCR.", path.name)
        ocr_text, success = _ocr_pdf_pages(path)
        if success:
            return ExtractionResult(
                ocr_text, page_count, method="tesseract", is_scanned=True
            )
        # No Tesseract available — return whatever we have
        return ExtractionResult(text, page_count, method="pdfplumber", is_scanned=True)

    return ExtractionResult(text, page_count, method="pdfplumber")


def _ocr_pdf_pages(path: Path) -> tuple[str, bool]:
    """
    Render each PDF page to an image with pypdfium2, then run Tesseract OCR.
    Returns (extracted_text, success).
    """
    if not _HAS_TESSERACT:
        logger.warning(
            "Tesseract not available. Install it and add to PATH for scanned PDF support."
        )
        return "", False

    if not _HAS_PDFIUM:
        logger.warning(
            "pypdfium2 not available. Cannot render scanned PDF pages."
        )
        return "", False

    try:
        pdf_doc = pdfium.PdfDocument(str(path))
        texts: list[str] = []
        for page_index in range(len(pdf_doc)):
            page = pdf_doc[page_index]
            # Render at 200 DPI (scale=200/72)
            bitmap = page.render(scale=200 / 72)
            pil_image = bitmap.to_pil()
            page_text = pytesseract.image_to_string(pil_image)
            texts.append(page_text)
        return "\n".join(texts), True
    except Exception as exc:
        logger.error("Tesseract OCR failed on %s: %s", path.name, exc)
        return "", False


# ── DOCX extraction ───────────────────────────────────────────────────────────

def _extract_from_docx(path: Path) -> ExtractionResult:
    """Extract text from a Word document using python-docx."""
    if not _HAS_DOCX:
        return ExtractionResult("", 0, "unavailable")

    try:
        document = docx.Document(str(path))
        paragraphs = [p.text for p in document.paragraphs if p.text.strip()]

        # Also extract text from tables
        table_texts: list[str] = []
        for table in document.tables:
            for row in table.rows:
                row_text = " | ".join(
                    cell.text.strip() for cell in row.cells if cell.text.strip()
                )
                if row_text:
                    table_texts.append(row_text)

        full_text = "\n".join(paragraphs + table_texts)
        return ExtractionResult(full_text, 1, method="python-docx")
    except Exception as exc:
        logger.error("python-docx failed on %s: %s", path.name, exc)
        return ExtractionResult("", 0, method="python-docx")


# ── Image extraction ──────────────────────────────────────────────────────────

def _extract_from_image(path: Path) -> ExtractionResult:
    """Run Tesseract OCR directly on an image file."""
    if not _HAS_TESSERACT:
        logger.warning("Tesseract not available — cannot extract text from image.")
        return ExtractionResult("", 1, method="unavailable", is_scanned=True)

    try:
        image = Image.open(str(path))
        text = pytesseract.image_to_string(image)
        return ExtractionResult(text, 1, method="tesseract", is_scanned=True)
    except Exception as exc:
        logger.error("Tesseract failed on %s: %s", path.name, exc)
        return ExtractionResult("", 1, method="tesseract", is_scanned=True)
