"""Stage 2: Catalog Validation, Direct Full PDF Extraction, Encoding & Quality Checks."""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import re
from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF

from app.knowledge.act_aliases import detect_act_alias
from app.knowledge.models import KnowledgeDocument

HAS_PYTESSERACT = bool(importlib.util.find_spec("pytesseract"))


@dataclass
class ExtractedPage:
    page_num: int
    text: str
    char_count: int
    is_empty: bool
    is_scanned: bool
    encoding_issues: int


@dataclass
class ExtractionResult:
    pages: list[ExtractedPage]
    page_count: int
    total_chars: int
    extraction_quality: str  # good | partial | poor | ocr_required | failed
    ocr_status: str          # not_needed | required | completed | low_confidence | failed
    ocr_confidence: float | None
    language: str
    quality_flags: list[str]
    error: str = ""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_script_language(sample: str, hint: str = "") -> str:
    if not sample.strip():
        return hint or "unknown"
    telugu = sum(1 for c in sample if "\u0c00" <= c <= "\u0c7f")
    devanagari = sum(1 for c in sample if "\u0900" <= c <= "\u097f")
    latin = sum(1 for c in sample if ("A" <= c <= "Z") or ("a" <= c <= "z"))
    if telugu > 40 and telugu > latin * 0.12:
        return "te" if telugu > latin else "en+te"
    if devanagari > 40 and devanagari > latin * 0.12:
        return "hi" if devanagari > latin else "en+hi"
    if latin > 20:
        return "en"
    return hint or "unknown"


def _clean_text(text: str) -> tuple[str, int]:
    """Normalize line endings and count replacement/control encoding artifacts."""
    if not text:
        return "", 0
    bad = text.count("\ufffd") + len(re.findall(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    # Collapse excessive blank lines while preserving paragraph breaks
    text = re.sub(r"\n{4,}", "\n\n\n", text)
    return text.strip(), bad


def extract_pdf_full(
    pdf_path: Path,
    language_hint: str = "",
    attempt_ocr: bool = False,
) -> ExtractionResult:
    """
    Re-extract ALL pages directly from the original PDF with NO arbitrary page cap.
    This fixes the 28 truncated statutes from the initial 200-page extraction pass.
    """
    flags: list[str] = []
    if not pdf_path.exists():
        return ExtractionResult([], 0, 0, "failed", "failed", None, "unknown", ["missing_file"], "File not found")

    try:
        doc = fitz.open(str(pdf_path))
    except Exception as exc:
        return ExtractionResult([], 0, 0, "failed", "failed", None, "unknown", ["corrupt_pdf"], str(exc)[:200])

    pages: list[ExtractedPage] = []
    empty_pages = 0
    scanned_pages = 0
    total_bad = 0
    total_chars = 0
    sample_buf: list[str] = []

    try:
        page_count = len(doc)
        if page_count == 0:
            return ExtractionResult([], 0, 0, "failed", "failed", None, "unknown", ["zero_pages"], "PDF has 0 pages")

        for idx in range(page_count):
            page = doc[idx]
            raw = page.get_text("text") or ""
            cleaned, bad = _clean_text(raw)
            chars = len(cleaned)
            is_empty = chars == 0
            # Heuristic: page has images/drawings and very few chars -> likely scanned
            is_scanned = chars < 60
            if is_empty:
                empty_pages += 1
            if is_scanned:
                scanned_pages += 1
            total_bad += bad
            total_chars += chars
            if idx < 8 and cleaned:
                sample_buf.append(cleaned[:1200])
            pages.append(
                ExtractedPage(
                    page_num=idx + 1,
                    text=cleaned,
                    char_count=chars,
                    is_empty=is_empty,
                    is_scanned=is_scanned,
                    encoding_issues=bad,
                )
            )
    finally:
        doc.close()

    lang = detect_script_language("\n".join(sample_buf), hint=language_hint)
    avg_chars = total_chars / max(page_count, 1)
    scanned_ratio = scanned_pages / max(page_count, 1)

    if total_bad > 20:
        flags.append("encoding_artifacts")
    if empty_pages > 0 and empty_pages / max(page_count, 1) > 0.15:
        flags.append(f"empty_pages:{empty_pages}/{page_count}")
    if scanned_pages > 0 and scanned_ratio > 0.1:
        flags.append(f"scanned_pages:{scanned_pages}/{page_count}")

    ocr_status = "not_needed"
    ocr_confidence: float | None = None

    if avg_chars < 80 or scanned_ratio > 0.70:
        if attempt_ocr and HAS_PYTESSERACT:
            ocr_status = "low_confidence"
            flags.append("ocr_not_executed_batch")
        else:
            ocr_status = "required"
            flags.append("ocr_required")
            if not HAS_PYTESSERACT:
                flags.append("tesseract_unavailable")
        quality = "ocr_required"
    elif total_bad > max(200, int(total_chars * 0.02)):
        quality = "poor"
        flags.append("broken_encoding_ratio_high")
    elif scanned_ratio > 0.25 or empty_pages / max(page_count, 1) > 0.25:
        quality = "partial"
    else:
        quality = "good"

    return ExtractionResult(
        pages=pages,
        page_count=page_count,
        total_chars=total_chars,
        extraction_quality=quality,
        ocr_status=ocr_status,
        ocr_confidence=ocr_confidence,
        language=lang,
        quality_flags=flags,
    )


def load_judi_catalog(corpus_root: Path) -> tuple[list[KnowledgeDocument], list[dict[str, str]]]:
    """
    Load & validate JUDI_Master_Index.csv against disk.
    Returns (documents, validation_issues).
    """
    catalog_csv = corpus_root / "00_Governance_and_Indexes" / "Master_Index" / "JUDI_Master_Index.csv"
    if not catalog_csv.exists():
        raise FileNotFoundError(f"JUDI master catalog not found: {catalog_csv}")

    issues: list[dict[str, str]] = []
    docs: list[KnowledgeDocument] = []
    seen_sha: dict[str, str] = {}

    with open(catalog_csv, "r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    for row in rows:
        doc_id = (row.get("doc_id") or "").strip()
        rel_path = (row.get("local_rel_path") or "").strip()
        title = (row.get("title") or "").strip()
        if not doc_id or not rel_path:
            issues.append({"doc_id": doc_id, "issue": "missing_doc_id_or_path"})
            continue

        full_path = corpus_root / rel_path
        flags: list[str] = []
        if not full_path.exists():
            issues.append({"doc_id": doc_id, "issue": f"missing_file:{rel_path}"})
            flags.append("missing_file")
            actual_sha = row.get("sha256", "")
            actual_size = 0
        else:
            actual_sha = sha256_file(full_path)
            actual_size = full_path.stat().st_size
            catalog_sha = (row.get("sha256") or "").strip()
            if catalog_sha and catalog_sha != actual_sha:
                issues.append({"doc_id": doc_id, "issue": "sha256_mismatch"})
                flags.append("sha256_mismatch")

        # Duplicate detection (primary stays indexed; duplicates linked)
        is_dup = False
        dup_of = None
        if actual_sha:
            if actual_sha in seen_sha:
                is_dup = True
                dup_of = seen_sha[actual_sha]
                flags.append(f"duplicate_of:{dup_of}")
            else:
                seen_sha[actual_sha] = doc_id

        # Treat catalog metadata as supplied evidence requiring caution
        if "[OCR/Manual Review Needed]" in title:
            flags.append("title_needs_review")
        if (row.get("extraction_truncated") or "").lower() == "true":
            flags.append("catalog_marked_truncated_will_reextract")
        if (row.get("needs_ocr") or "").lower() == "true":
            flags.append("catalog_marked_ocr")

        # Normalize approval status: OCR-failed/corrupt/duplicate quarantined from primary index
        # Public legislation/rules/judgments with valid extraction are approved INTERNAL references.
        needs_ocr_cat = (row.get("needs_ocr") or "").lower() == "true"
        approval = "quarantined" if (needs_ocr_cat or is_dup or "missing_file" in flags) else "approved"

        # Derive language cleanly
        lang_raw = (row.get("language") or "en").lower()
        if "telugu" in lang_raw:
            lang = "te" if "bilingual" not in lang_raw else "en+te"
        elif "hindi" in lang_raw:
            lang = "hi" if "bilingual" not in lang_raw else "en+hi"
        else:
            lang = "en"

        page_count = 0
        try:
            page_count = int(row.get("page_count") or 0)
        except ValueError:
            flags.append("invalid_page_count")

        doc = KnowledgeDocument(
            doc_id=doc_id,
            title=title or full_path.stem,
            document_type=(row.get("doc_type") or "Legal Document").strip(),
            category=(row.get("category") or "General").strip(),
            legal_subject=(row.get("legal_subject") or "").strip(),
            act_or_rule_name=(row.get("act_or_rule_name") or title).strip(),
            act_number=(row.get("act_number") or "").strip(),
            year=(row.get("year") or "").strip(),
            jurisdiction=(row.get("jurisdiction") or "Central (All India)").strip(),
            issuing_authority=(row.get("issuing_authority") or "").strip(),
            publication_date=(row.get("download_date") or "").strip(),
            effective_date=(row.get("commencement_date") or "").strip(),
            amendment_date=(row.get("amendment_date") or "").strip(),
            current_status=(row.get("current_status") or "Verify Status").strip(),
            source_portal=(row.get("source_portal") or "").strip(),
            source_url=(row.get("source_url") or "").strip(),
            original_rel_path=rel_path,
            sha256=actual_sha,
            file_size_bytes=actual_size,
            page_count=page_count,
            language=lang,
            extraction_quality="ocr_required" if needs_ocr_cat else "pending",
            ocr_status="required" if needs_ocr_cat else "not_needed",
            ocr_confidence=None,
            is_duplicate=is_dup,
            duplicate_of_doc_id=dup_of,
            court_unit="*",
            section_scope="*",
            access_classification="INTERNAL",
            approval_status=approval,
            current_version=1,
            pipeline_version="2.0.0",
            quality_flags=flags,
        )
        # Validate act alias detection for reference logging
        _ = detect_act_alias(doc.title)
        docs.append(doc)

    return docs, issues
