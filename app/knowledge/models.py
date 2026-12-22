from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class KnowledgeDocument:
    doc_id: str
    title: str
    document_type: str = "Unknown"
    category: str = "General"
    legal_subject: str = ""
    act_or_rule_name: str = ""
    act_number: str = ""
    year: str = ""
    jurisdiction: str = ""
    issuing_authority: str = ""
    publication_date: str = ""
    effective_date: str = ""
    amendment_date: str = ""
    current_status: str = "Unknown"
    source_portal: str = ""
    source_url: str = ""
    original_rel_path: str = ""
    sha256: str = ""
    file_size_bytes: int = 0
    page_count: int = 0
    language: str = "English"
    extraction_quality: str = "pending"
    ocr_status: str = "not_needed"
    ocr_confidence: float | None = None
    is_duplicate: bool = False
    duplicate_of_doc_id: str | None = None
    court_unit: str = "*"
    section_scope: str = "*"
    access_classification: str = "INTERNAL"
    approval_status: str = "approved"
    current_version: int = 1
    pipeline_version: str = "2.0.0"
    quality_flags: list[str] = field(default_factory=list)

    def to_public_dict(self) -> dict[str, Any]:
        """Return metadata safe for API exposure (no local filesystem paths!)."""
        d = asdict(self)
        d.pop("original_rel_path", None)
        d["source_endpoint"] = f"/knowledge/sources/{self.doc_id}/pdf"
        return d


@dataclass
class DocumentChunk:
    chunk_id: str
    doc_id: str
    document_version: int
    parent_chunk_id: str | None
    chunk_level: str
    section_number: str
    article_number: str
    act_alias: str
    heading_hierarchy: str
    page_start: int | None
    page_end: int | None
    paragraph_id: str
    char_offset_start: int | None
    char_offset_end: int | None
    token_estimate: int
    content: str
    jurisdiction: str
    effective_date: str
    current_status: str
    access_classification: str
    court_unit: str
    section_scope: str
    quality_flags: list[str]
    content_hash: str


@dataclass
class RetrievedEvidence:
    citation_id: str  # e.g., "C1", "C2"
    chunk_id: str
    doc_id: str
    doc_title: str
    doc_category: str
    doc_type: str
    act_alias: str
    section_number: str
    article_number: str
    heading_hierarchy: str
    page_start: int | None
    page_end: int | None
    jurisdiction: str
    effective_date: str
    current_status: str
    extraction_quality: str
    content: str
    parent_context: str = ""
    score: float = 0.0
    match_sources: list[str] = field(default_factory=list)

    def to_citation_dict(self) -> dict[str, Any]:
        excerpt = self.content.strip().replace("\n", " ")
        if len(excerpt) > 360:
            excerpt = excerpt[:357] + "..."
        page_label = (
            f"p. {self.page_start}"
            if self.page_start and (not self.page_end or self.page_end == self.page_start)
            else (f"pp. {self.page_start}-{self.page_end}" if self.page_start else "Page unavailable")
        )
        pdf_url = (
            f"/knowledge/sources/{self.doc_id}/pdf#page={self.page_start}"
            if self.page_start
            else f"/knowledge/sources/{self.doc_id}/pdf"
        )
        return {
            "citation_id": self.citation_id,
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "title": self.doc_title,
            "category": self.doc_category,
            "doc_type": self.doc_type,
            "provision": self.section_number or self.article_number or self.heading_hierarchy[:90],
            "heading": self.heading_hierarchy[:160],
            "page_start": self.page_start,
            "page_end": self.page_end,
            "page_label": page_label,
            "jurisdiction": self.jurisdiction,
            "current_status": self.current_status,
            "extraction_quality": self.extraction_quality,
            "excerpt": excerpt,
            "pdf_url": pdf_url,
            "score": round(self.score, 5),
            "match_sources": self.match_sources,
        }


@dataclass
class QueryAnalysis:
    original_query: str
    normalized_query: str
    exact_provisions: list[tuple[str, str]]  # (act_alias, number)
    mentioned_acts: list[str]
    is_comparison: bool = False
    is_temporal: bool = False
    is_routing: bool = False
    is_procedure: bool = False
    is_ap_specific: bool = False
    detected_language: str = "en"
    target_jurisdictions: list[str] = field(default_factory=list)
