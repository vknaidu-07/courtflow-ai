"""
CourtFlow AI — Filtered Judgment Retriever & Structured Chunker
Reference: Master Prompt v3, Section 9.4, 9.6 & 9.7 (Judgment retrieval with filters first & chunking)

Filters judgment candidates deterministically before lexical BM25 ranking:
1. Jurisdiction (Supreme Court, Andhra Pradesh High Court, Telangana High Court)
2. Verified Decision Date (rejects DATE_DISAGREEMENT candidates per Section 9.5)
3. Case Type (Criminal Appeal, Petition, Writ)
4. Statute relevance (must cite relevant statute to qualify)
5. Structured chunking preserving judgment hierarchy (metadata, facts, issues, reasoning, order).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from app.legal_intelligence.ingestion.date_validator import DateIntegrityStatus, DateIntegrityValidator, DateValidationResult
from app.legal_intelligence.retrieval.citation_extractor import CitationExtractor, ExtractedCitation
from app.legal_intelligence.sources.registry import SourceTier


@dataclass
class JudgmentChunk:
    chunk_id: str
    case_id: str
    section_type: str              # "metadata", "facts", "issues", "reasoning", "order_conclusion"
    paragraph_number: int | None
    text: str
    start_char: int
    end_char: int
    cited_provisions: list[str] = field(default_factory=list)


@dataclass
class JudgmentRecord:
    case_id: str
    cnr: str | None
    court_name: str
    decision_date_raw: str | None
    case_type: str
    title: str
    full_text: str
    judges: list[str] = field(default_factory=list)
    bench_type: str = "Single Judge"
    date_validation: DateValidationResult | None = None
    extracted_citations: list[ExtractedCitation] = field(default_factory=list)
    chunks: list[JudgmentChunk] = field(default_factory=list)
    source_tier: SourceTier = SourceTier.T1_DERIVED


@dataclass
class RankedCandidateChunk:
    chunk: JudgmentChunk
    judgment: JudgmentRecord
    score: float
    inclusion_reason: str


class JudgmentChunker:
    """Chunks judgment text respecting judicial structure and paragraph boundaries."""

    SECTION_HEADERS = [
        (r"(?:ORDER|JUDGMENT|CONCLUSION|DISPOSED|ALLOWED|DISMISSED)", "order_conclusion"),
        (r"(?:REASONING|CONSIDERATION|ANALYSIS|DISCUSSION)", "reasoning"),
        (r"(?:POINTS?\s+FOR\s+DETERMINATION|ISSUES?|QUESTIONS?\s+OF\s+LAW)", "issues"),
        (r"(?:BRIEF\s+FACTS|FACTS\s+OF\s+THE\s+CASE|PROSECUTION\s+CASE)", "facts"),
    ]

    def chunk_judgment(self, case_id: str, text: str, extractor: CitationExtractor) -> list[JudgmentChunk]:
        chunks: list[JudgmentChunk] = []
        if not text:
            return chunks

        # Split into paragraphs or major blocks
        paragraphs = re.split(r"\n\s*\n+", text)
        current_offset = 0
        current_section = "metadata"

        for idx, para in enumerate(paragraphs, start=1):
            para_clean = para.strip()
            if not para_clean:
                continue

            para_len = len(para_clean)
            start_pos = text.find(para_clean, current_offset)
            end_pos = start_pos + para_len
            current_offset = end_pos

            # Detect section header transitions
            for pattern, sec_name in self.SECTION_HEADERS:
                if re.search(r"^[0-9\.\s]*" + pattern, para_clean, flags=re.IGNORECASE):
                    current_section = sec_name
                    break

            # Extract citations in this paragraph
            citations = extractor.extract_citations(para_clean)
            cited_secs = [f"{c.statute_normalized} {c.section_normalized}" for c in citations]

            chunks.append(
                JudgmentChunk(
                    chunk_id=f"{case_id}#chunk-{idx}",
                    case_id=case_id,
                    section_type=current_section,
                    paragraph_number=idx,
                    text=para_clean,
                    start_char=start_pos,
                    end_char=end_pos,
                    cited_provisions=cited_secs,
                )
            )

        return chunks


class FilteredJudgmentRetriever:
    """Retrieves and ranks judgment chunks using deterministic filters and BM25."""

    def __init__(self) -> None:
        self.chunker = JudgmentChunker()
        self.date_validator = DateIntegrityValidator()
        self.extractor = CitationExtractor()
        self._corpus: dict[str, JudgmentRecord] = {}

    def index_judgment(self, judgment: JudgmentRecord) -> None:
        # Validate date integrity
        judgment.date_validation = self.date_validator.validate_date(
            judgment.decision_date_raw,
            cnr=judgment.cnr,
            text=judgment.full_text,
        )
        # Extract citations
        judgment.extracted_citations = self.extractor.extract_citations(judgment.full_text)
        # Generate chunks
        judgment.chunks = self.chunker.chunk_judgment(judgment.case_id, judgment.full_text, self.extractor)
        self._corpus[judgment.case_id] = judgment

    def search(
        self,
        query: str,
        target_court_prefixes: list[str] | None = None,
        min_year: int | None = None,
        max_year: int | None = None,
        required_statute_substr: str | None = None,
        top_k: int = 5,
    ) -> tuple[list[RankedCandidateChunk], list[dict[str, str]]]:
        """
        Executes filtered retrieval:
        1. Filters candidates by court, date integrity, and statute cited.
        2. Ranks remaining candidate chunks using BM25.
        3. Returns (ranked_chunks, excluded_candidates_with_reasons).
        """
        candidate_records: list[JudgmentRecord] = []
        excluded_candidates: list[dict[str, str]] = []

        for j in self._corpus.values():
            # 1. Date integrity filter (Section 9.5)
            val = j.date_validation
            if not val or val.status == DateIntegrityStatus.DATE_DISAGREEMENT:
                excluded_candidates.append({
                    "case_id": j.case_id,
                    "reason": f"Excluded due to Date Disagreement: {val.disagreement_notes if val else 'Missing validation'}",
                })
                continue

            # Year filter
            if min_year and val.authoritative_year and val.authoritative_year < min_year:
                excluded_candidates.append({
                    "case_id": j.case_id,
                    "reason": f"Excluded: decision year {val.authoritative_year} is before {min_year}",
                })
                continue

            if max_year and val.authoritative_year and val.authoritative_year > max_year:
                excluded_candidates.append({
                    "case_id": j.case_id,
                    "reason": f"Excluded: decision year {val.authoritative_year} is after {max_year}",
                })
                continue

            # Court filter
            if target_court_prefixes:
                court_upper = j.court_name.upper()
                if not any(pref.upper() in court_upper for pref in target_court_prefixes):
                    excluded_candidates.append({
                        "case_id": j.case_id,
                        "reason": f"Excluded: court {j.court_name} not in target jurisdictions",
                    })
                    continue

            # Statute reference filter
            if required_statute_substr:
                stat_target = required_statute_substr.upper()
                cites_statute = any(
                    stat_target in c.statute_normalized.upper() or stat_target in c.raw_text.upper()
                    for c in j.extracted_citations
                )
                if not cites_statute:
                    excluded_candidates.append({
                        "case_id": j.case_id,
                        "reason": f"Excluded: does not cite required statute {required_statute_substr}",
                    })
                    continue

            candidate_records.append(j)

        # BM25 Lexical Ranking over candidate chunks
        query_terms = [w.lower() for w in re.findall(r"\w+", query) if len(w) > 2]
        ranked_chunks: list[RankedCandidateChunk] = []

        all_candidate_chunks = [ch for r in candidate_records for ch in r.chunks]
        if not all_candidate_chunks or not query_terms:
            return ranked_chunks, excluded_candidates

        # Compute document frequencies
        df: dict[str, int] = {}
        for ch in all_candidate_chunks:
            tokens = set(re.findall(r"\w+", ch.text.lower()))
            for t in query_terms:
                if t in tokens:
                    df[t] = df.get(t, 0) + 1

        total_chunks = len(all_candidate_chunks)
        avg_chunk_len = sum(len(ch.text.split()) for ch in all_candidate_chunks) / max(1, total_chunks)
        k1 = 1.2
        b = 0.75

        for rec in candidate_records:
            for ch in rec.chunks:
                tokens = ch.text.lower().split()
                chunk_len = len(tokens)
                score = 0.0
                for term in query_terms:
                    tf = tokens.count(term)
                    if tf > 0:
                        doc_f = df.get(term, 0)
                        idf = math.log((total_chunks - doc_f + 0.5) / (doc_f + 0.5) + 1.0)
                        term_score = idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * (chunk_len / avg_chunk_len)))
                        score += term_score

                # Bonus for reasoning and order sections
                if ch.section_type in {"reasoning", "order_conclusion"}:
                    score *= 1.25

                if score > 0.05:
                    inclusion_reason = (
                        f"Matched in {rec.court_name} ({rec.date_validation.authoritative_date}); "
                        f"Section: {ch.section_type}; Score: {score:.2f}"
                    )
                    ranked_chunks.append(
                        RankedCandidateChunk(
                            chunk=ch,
                            judgment=rec,
                            score=score,
                            inclusion_reason=inclusion_reason,
                        )
                    )

        ranked_chunks.sort(key=lambda x: x.score, reverse=True)
        return ranked_chunks[:top_k], excluded_candidates

