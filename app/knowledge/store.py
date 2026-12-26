"""Dual-ready Knowledge Store (SQLite FTS5 + exact provision + embeddings for local/offline; mirrors 0009_knowledge_rag.sql)."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.knowledge.embeddings import format_embedding_text
from app.knowledge.models import DocumentChunk, KnowledgeDocument


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


GENERIC_LEGAL_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
    "what", "which", "who", "when", "where", "how", "why", "can", "could", "should",
    "would", "will", "does", "did", "has", "have", "had", "into", "about", "under",
    "over", "between", "after", "before", "their", "there", "then", "than", "any",
    "all", "but", "not", "you", "your", "please", "tell", "give", "show", "me", "my",
    "wants", "want", "because", "appears", "discloses", "applies", "apply", "exact",
    "case", "under", "india", "indian", "andhra", "pradesh", "rules", "rule",
    "section", "sections", "article", "act", "code", "order", "new", "old", "which",
    "committed", "offence", "offense", "regarding", "required", "handles", "branch",
    "department", "high", "court", "practice", "circular", "orders",
}


def _safe_fts_query(text: str, *, exclude_act_title_words: bool = False, max_tokens: int = 10) -> str:
    """Convert raw user query into a safe FTS5 OR match query (no syntax injection)."""
    # Extract alphanumeric tokens (including Unicode Telugu/Devanagari)
    tokens = re.findall(r"[\w]+", text, flags=re.UNICODE)
    base_stop = {
        "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
        "what", "which", "who", "when", "where", "how", "why", "can", "could", "should",
        "would", "will", "does", "did", "has", "have", "had", "into", "about", "under",
        "over", "between", "after", "before", "their", "there", "then", "than", "any",
        "all", "but", "not", "you", "your", "please", "tell", "give", "show", "me", "my",
    }
    strict_stop = GENERIC_LEGAL_STOPWORDS if exclude_act_title_words else base_stop
    filtered = [t.lower() for t in tokens if len(t) >= 2 and t.lower() not in strict_stop]
    if not filtered:
        filtered = [t.lower() for t in tokens if len(t) >= 2 and t.lower() not in base_stop]
    if not filtered:
        filtered = [t.lower() for t in tokens[:6] if t]
    # Preserve key domain terms (exclude pure years only when enough other terms exist)
    non_year = [t for t in filtered if not (len(t) == 4 and t.isdigit())]
    if len(non_year) >= 2:
        filtered = non_year
    dedup: list[str] = []
    seen = set()
    for t in sorted(filtered, key=lambda tok: (len(tok) >= 4, len(tok)), reverse=True):
        if t not in seen:
            seen.add(t)
            dedup.append(f'"{t}"')
        if len(dedup) >= max_tokens:
            break
    return " OR ".join(dedup)


class SQLiteKnowledgeStore:
    """
    Production-minded local knowledge store mirroring the PostgreSQL 0009_knowledge_rag.sql schema.
    Supports incremental hash-based ingestion, FTS5 BM25, exact provision lookup, versioning,
    approval records, ingestion job tracking, and citation audit persistence.
    """

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA synchronous=NORMAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")
        self._act_docs_cache: dict[tuple[str, bool], list[str]] = {}
        self._act_docs_version: str = ""
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS knowledge_documents (
                    doc_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    document_type TEXT NOT NULL,
                    category TEXT NOT NULL,
                    legal_subject TEXT NOT NULL DEFAULT '',
                    act_or_rule_name TEXT NOT NULL DEFAULT '',
                    act_number TEXT NOT NULL DEFAULT '',
                    year TEXT NOT NULL DEFAULT '',
                    jurisdiction TEXT NOT NULL DEFAULT '',
                    issuing_authority TEXT NOT NULL DEFAULT '',
                    publication_date TEXT NOT NULL DEFAULT '',
                    effective_date TEXT NOT NULL DEFAULT '',
                    amendment_date TEXT NOT NULL DEFAULT '',
                    current_status TEXT NOT NULL DEFAULT '',
                    source_portal TEXT NOT NULL DEFAULT '',
                    source_url TEXT NOT NULL DEFAULT '',
                    original_rel_path TEXT NOT NULL DEFAULT '',
                    sha256 TEXT NOT NULL,
                    file_size_bytes INTEGER NOT NULL DEFAULT 0,
                    page_count INTEGER NOT NULL DEFAULT 0,
                    language TEXT NOT NULL DEFAULT 'en',
                    extraction_quality TEXT NOT NULL DEFAULT 'pending',
                    ocr_status TEXT NOT NULL DEFAULT 'not_needed',
                    ocr_confidence REAL,
                    is_duplicate INTEGER NOT NULL DEFAULT 0,
                    duplicate_of_doc_id TEXT,
                    court_unit TEXT NOT NULL DEFAULT '*',
                    section_scope TEXT NOT NULL DEFAULT '*',
                    access_classification TEXT NOT NULL DEFAULT 'INTERNAL',
                    approval_status TEXT NOT NULL DEFAULT 'approved',
                    current_version INTEGER NOT NULL DEFAULT 1,
                    pipeline_version TEXT NOT NULL DEFAULT '2.0.0',
                    quality_flags TEXT NOT NULL DEFAULT '[]',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS document_versions (
                    id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    version_number INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    pipeline_version TEXT NOT NULL,
                    page_count INTEGER NOT NULL DEFAULT 0,
                    extracted_chars INTEGER NOT NULL DEFAULT 0,
                    extraction_quality TEXT NOT NULL,
                    change_summary TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (doc_id) REFERENCES knowledge_documents(doc_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS document_chunks (
                    chunk_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    document_version INTEGER NOT NULL DEFAULT 1,
                    parent_chunk_id TEXT,
                    chunk_level TEXT NOT NULL,
                    section_number TEXT NOT NULL DEFAULT '',
                    article_number TEXT NOT NULL DEFAULT '',
                    act_alias TEXT NOT NULL DEFAULT '',
                    heading_hierarchy TEXT NOT NULL DEFAULT '',
                    page_start INTEGER,
                    page_end INTEGER,
                    paragraph_id TEXT NOT NULL DEFAULT '',
                    char_offset_start INTEGER,
                    char_offset_end INTEGER,
                    token_estimate INTEGER NOT NULL DEFAULT 0,
                    content TEXT NOT NULL,
                    jurisdiction TEXT NOT NULL DEFAULT '',
                    effective_date TEXT NOT NULL DEFAULT '',
                    current_status TEXT NOT NULL DEFAULT '',
                    access_classification TEXT NOT NULL DEFAULT 'INTERNAL',
                    court_unit TEXT NOT NULL DEFAULT '*',
                    section_scope TEXT NOT NULL DEFAULT '*',
                    quality_flags TEXT NOT NULL DEFAULT '[]',
                    content_hash TEXT NOT NULL,
                    FOREIGN KEY (doc_id) REFERENCES knowledge_documents(doc_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_dc_doc ON document_chunks(doc_id);
                CREATE INDEX IF NOT EXISTS idx_dc_parent ON document_chunks(parent_chunk_id);
                CREATE INDEX IF NOT EXISTS idx_dc_exact ON document_chunks(act_alias, section_number);
                CREATE INDEX IF NOT EXISTS idx_dc_art ON document_chunks(act_alias, article_number);
                CREATE INDEX IF NOT EXISTS idx_kd_sha ON knowledge_documents(sha256);
                CREATE INDEX IF NOT EXISTS idx_kd_cat ON knowledge_documents(category, approval_status);

                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    doc_id UNINDEXED,
                    heading_hierarchy,
                    section_number,
                    article_number,
                    content,
                    tokenize = 'unicode61'
                );

                CREATE TABLE IF NOT EXISTS ingestion_jobs (
                    job_id TEXT PRIMARY KEY,
                    started_by TEXT NOT NULL,
                    pipeline_version TEXT NOT NULL,
                    status TEXT NOT NULL,
                    docs_total INTEGER NOT NULL DEFAULT 0,
                    docs_processed INTEGER NOT NULL DEFAULT 0,
                    docs_skipped INTEGER NOT NULL DEFAULT 0,
                    docs_failed INTEGER NOT NULL DEFAULT 0,
                    docs_ocr_required INTEGER NOT NULL DEFAULT 0,
                    chunks_written INTEGER NOT NULL DEFAULT 0,
                    error_summary TEXT NOT NULL DEFAULT '',
                    metrics_json TEXT NOT NULL DEFAULT '{}',
                    started_at TEXT NOT NULL,
                    finished_at TEXT
                );

                CREATE TABLE IF NOT EXISTS citation_references (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    message_id TEXT NOT NULL DEFAULT '',
                    citation_label TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    chunk_id TEXT,
                    page_start INTEGER,
                    page_end INTEGER,
                    section_number TEXT NOT NULL DEFAULT '',
                    excerpt TEXT NOT NULL DEFAULT '',
                    validated INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS knowledge_approvals (
                    id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    version_number INTEGER NOT NULL DEFAULT 1,
                    previous_status TEXT NOT NULL,
                    new_status TEXT NOT NULL,
                    reviewer_employee_id TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS meta_kv (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def get_corpus_version(self) -> str:
        with self._lock:
            row = self._conn.execute("SELECT value FROM meta_kv WHERE key='corpus_version'").fetchone()
            return str(row["value"]) if row else "0"

    def bump_corpus_version(self) -> str:
        val = f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
        with self._lock:
            self._conn.execute(
                "INSERT INTO meta_kv(key, value) VALUES('corpus_version', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (val,),
            )
            self._conn.commit()
        return val

    def get_doc_hash_info(self, doc_id: str) -> tuple[str, str, int] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT sha256, pipeline_version, current_version FROM knowledge_documents WHERE doc_id = ?",
                (doc_id,),
            ).fetchone()
            if not row:
                return None
            return (str(row["sha256"]), str(row["pipeline_version"]), int(row["current_version"]))

    def upsert_document(
        self,
        doc: KnowledgeDocument,
        chunks: list[DocumentChunk],
        extracted_chars: int,
        change_summary: str = "",
    ) -> None:
        now = _utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO knowledge_documents (
                    doc_id, title, document_type, category, legal_subject, act_or_rule_name,
                    act_number, year, jurisdiction, issuing_authority, publication_date,
                    effective_date, amendment_date, current_status, source_portal, source_url,
                    original_rel_path, sha256, file_size_bytes, page_count, language,
                    extraction_quality, ocr_status, ocr_confidence, is_duplicate,
                    duplicate_of_doc_id, court_unit, section_scope, access_classification,
                    approval_status, current_version, pipeline_version, quality_flags, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(doc_id) DO UPDATE SET
                    title=excluded.title, document_type=excluded.document_type,
                    category=excluded.category, legal_subject=excluded.legal_subject,
                    act_or_rule_name=excluded.act_or_rule_name, act_number=excluded.act_number,
                    year=excluded.year, jurisdiction=excluded.jurisdiction,
                    issuing_authority=excluded.issuing_authority, effective_date=excluded.effective_date,
                    amendment_date=excluded.amendment_date, current_status=excluded.current_status,
                    source_portal=excluded.source_portal, source_url=excluded.source_url,
                    original_rel_path=excluded.original_rel_path, sha256=excluded.sha256,
                    file_size_bytes=excluded.file_size_bytes, page_count=excluded.page_count,
                    language=excluded.language, extraction_quality=excluded.extraction_quality,
                    ocr_status=excluded.ocr_status, ocr_confidence=excluded.ocr_confidence,
                    is_duplicate=excluded.is_duplicate, duplicate_of_doc_id=excluded.duplicate_of_doc_id,
                    approval_status=excluded.approval_status, current_version=excluded.current_version,
                    pipeline_version=excluded.pipeline_version, quality_flags=excluded.quality_flags,
                    updated_at=excluded.updated_at
                """,
                (
                    doc.doc_id, doc.title, doc.document_type, doc.category, doc.legal_subject,
                    doc.act_or_rule_name, doc.act_number, doc.year, doc.jurisdiction,
                    doc.issuing_authority, doc.publication_date, doc.effective_date,
                    doc.amendment_date, doc.current_status, doc.source_portal, doc.source_url,
                    doc.original_rel_path, doc.sha256, doc.file_size_bytes, doc.page_count,
                    doc.language, doc.extraction_quality, doc.ocr_status, doc.ocr_confidence,
                    1 if doc.is_duplicate else 0, doc.duplicate_of_doc_id, doc.court_unit,
                    doc.section_scope, doc.access_classification, doc.approval_status,
                    doc.current_version, doc.pipeline_version,
                    json.dumps(doc.quality_flags, ensure_ascii=False), now,
                ),
            )
            self._conn.execute(
                """
                INSERT INTO document_versions(id, doc_id, version_number, sha256, pipeline_version,
                    page_count, extracted_chars, extraction_quality, change_summary, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    str(uuid.uuid4()), doc.doc_id, doc.current_version, doc.sha256,
                    doc.pipeline_version, doc.page_count, extracted_chars,
                    doc.extraction_quality, change_summary, now,
                ),
            )
            # Replace chunks cleanly for this doc_id
            self._conn.execute("DELETE FROM chunks_fts WHERE doc_id = ?", (doc.doc_id,))
            self._conn.execute("DELETE FROM document_chunks WHERE doc_id = ?", (doc.doc_id,))
            if chunks:
                self._conn.executemany(
                    """
                    INSERT INTO document_chunks (
                        chunk_id, doc_id, document_version, parent_chunk_id, chunk_level,
                        section_number, article_number, act_alias, heading_hierarchy,
                        page_start, page_end, paragraph_id, char_offset_start, char_offset_end,
                        token_estimate, content, jurisdiction, effective_date, current_status,
                        access_classification, court_unit, section_scope, quality_flags, content_hash
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    [
                        (
                            c.chunk_id, c.doc_id, c.document_version, c.parent_chunk_id,
                            c.chunk_level, c.section_number, c.article_number, c.act_alias,
                            c.heading_hierarchy, c.page_start, c.page_end, c.paragraph_id,
                            c.char_offset_start, c.char_offset_end, c.token_estimate, c.content,
                            c.jurisdiction, c.effective_date, c.current_status,
                            c.access_classification, c.court_unit, c.section_scope,
                            json.dumps(c.quality_flags, ensure_ascii=False), c.content_hash,
                        )
                        for c in chunks
                    ],
                )
                self._conn.executemany(
                    """
                    INSERT INTO chunks_fts(chunk_id, doc_id, heading_hierarchy, section_number, article_number, content)
                    VALUES (?,?,?,?,?,?)
                    """,
                    [
                        (c.chunk_id, c.doc_id, c.heading_hierarchy, c.section_number, c.article_number, c.content)
                        for c in chunks
                    ],
                )
            self._conn.commit()

    def create_job(self, started_by: str, pipeline_version: str, docs_total: int) -> str:
        jid = str(uuid.uuid4())
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO ingestion_jobs(job_id, started_by, pipeline_version, status, docs_total, started_at)
                VALUES (?,?,?,'running',?,?)
                """,
                (jid, started_by, pipeline_version, docs_total, _utc_now()),
            )
            self._conn.commit()
        return jid

    def finish_job(self, job_id: str, status: str, stats: dict[str, Any], error_summary: str = "") -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE ingestion_jobs SET
                    status=?, docs_processed=?, docs_skipped=?, docs_failed=?,
                    docs_ocr_required=?, chunks_written=?, error_summary=?,
                    metrics_json=?, finished_at=?
                WHERE job_id=?
                """,
                (
                    status,
                    int(stats.get("processed", 0)),
                    int(stats.get("skipped", 0)),
                    int(stats.get("failed", 0)),
                    int(stats.get("ocr_required", 0)),
                    int(stats.get("chunks_written", 0)),
                    error_summary,
                    json.dumps(stats, ensure_ascii=False),
                    _utc_now(),
                    job_id,
                ),
            )
            self._conn.commit()

    def list_jobs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM ingestion_jobs ORDER BY started_at DESC LIMIT ?", (limit,)
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["metrics"] = json.loads(d.pop("metrics_json") or "{}")
                out.append(d)
            return out

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM knowledge_documents WHERE doc_id = ?", (doc_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["is_duplicate"] = bool(d["is_duplicate"])
            d["quality_flags"] = json.loads(d["quality_flags"] or "[]")
            return d

    def list_documents(
        self,
        *,
        query: str = "",
        category: str = "",
        jurisdiction: str = "",
        approval_status: str = "",
        include_unapproved: bool = False,
        max_rank: int = 3,
        court_unit: str = "",
        permitted_sections: set[str] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses = ["1=1"]
        params: list[Any] = []
        if not include_unapproved:
            clauses.append("approval_status = 'approved'")
        elif approval_status:
            clauses.append("approval_status = ?")
            params.append(approval_status)
        if category:
            clauses.append("category = ?")
            params.append(category)
        if jurisdiction:
            clauses.append("jurisdiction LIKE ?")
            params.append(f"%{jurisdiction}%")
        if query:
            clauses.append("(title LIKE ? OR legal_subject LIKE ? OR act_or_rule_name LIKE ? OR doc_id LIKE ?)")
            q = f"%{query}%"
            params.extend([q, q, q, q])
        if court_unit:
            clauses.append("(court_unit = '*' OR court_unit = ?)")
            params.append(court_unit)
        allowed_classes = [c for c, r in [("INTERNAL", 1), ("RESTRICTED", 2), ("CONFIDENTIAL", 3)] if r <= max_rank]
        if not allowed_classes:
            return []
        placeholders = ",".join("?" for _ in allowed_classes)
        clauses.append(f"access_classification IN ({placeholders})")
        params.extend(allowed_classes)

        sql = f"SELECT * FROM knowledge_documents WHERE {' AND '.join(clauses)} ORDER BY doc_id ASC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            if d["section_scope"] != "*" and permitted_sections is not None and d["section_scope"] not in permitted_sections:
                continue
            d["is_duplicate"] = bool(d["is_duplicate"])
            d["quality_flags"] = json.loads(d["quality_flags"] or "[]")
            out.append(d)
        return out

    def approve_document(self, doc_id: str, new_status: str, reviewer_id: str, notes: str = "") -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT approval_status, current_version FROM knowledge_documents WHERE doc_id=?", (doc_id,)).fetchone()
            if not row:
                return None
            prev = str(row["approval_status"])
            ver = int(row["current_version"])
            self._conn.execute(
                "UPDATE knowledge_documents SET approval_status=?, updated_at=? WHERE doc_id=?",
                (new_status, _utc_now(), doc_id),
            )
            self._conn.execute(
                """
                INSERT INTO knowledge_approvals(id, doc_id, version_number, previous_status, new_status, reviewer_employee_id, notes, created_at)
                VALUES (?,?,?,?,?,?,?,?)
                """,
                (str(uuid.uuid4()), doc_id, ver, prev, new_status, reviewer_id, notes, _utc_now()),
            )
            self._conn.commit()
        self.bump_corpus_version()
        return self.get_document(doc_id)

    def get_all_approved_chunks_for_embedding(self) -> list[tuple[str, str]]:
        """Return (chunk_id, structured_text_for_embedding) for all non-duplicate approved chunks."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT c.chunk_id, d.title, d.jurisdiction, c.act_alias,
                       c.section_number, c.article_number, c.heading_hierarchy, c.content
                FROM document_chunks c
                JOIN knowledge_documents d ON d.doc_id = c.doc_id
                WHERE d.approval_status = 'approved' AND d.is_duplicate = 0
                ORDER BY c.chunk_id ASC
                """
            ).fetchall()
            return [
                (
                    str(r["chunk_id"]),
                    format_embedding_text(
                        str(r["title"] or ""),
                        str(r["heading_hierarchy"] or ""),
                        str(r["content"] or ""),
                        act_alias=str(r["act_alias"] or ""),
                        jurisdiction=str(r["jurisdiction"] or ""),
                        section_number=str(r["section_number"] or ""),
                        article_number=str(r["article_number"] or ""),
                        max_content_chars=1800,
                    ),
                )
                for r in rows
            ]

    def _doc_ids_for_acts(self, act_aliases: list[str], include_unapproved: bool) -> list[str]:
        ver = self.get_corpus_version()
        if ver != self._act_docs_version:
            self._act_docs_cache.clear()
            self._act_docs_version = ver
        out: list[str] = []
        seen: set[str] = set()
        missing: list[str] = []
        for alias in act_aliases:
            key = (alias, include_unapproved)
            cached = self._act_docs_cache.get(key)
            if cached is None:
                missing.append(alias)
            else:
                for did in cached:
                    if did not in seen:
                        seen.add(did)
                        out.append(did)
        if missing:
            ph = ",".join("?" for _ in missing)
            approval_clause = "1=1" if include_unapproved else "d.approval_status = 'approved'"
            rows = self._conn.execute(
                f"""
                SELECT DISTINCT c.act_alias, c.doc_id
                FROM document_chunks c
                JOIN knowledge_documents d ON d.doc_id = c.doc_id
                WHERE c.act_alias IN ({ph})
                  AND d.is_duplicate = 0
                  AND {approval_clause}
                """,
                missing,
            ).fetchall()
            grouped: dict[str, list[str]] = {a: [] for a in missing}
            for r in rows:
                grouped[str(r["act_alias"])].append(str(r["doc_id"]))
            for a, dids in grouped.items():
                self._act_docs_cache[(a, include_unapproved)] = dids
                for did in dids:
                    if did not in seen:
                        seen.add(did)
                        out.append(did)
        return out

    def fts_search(
        self,
        query: str,
        *,
        limit: int = 30,
        max_rank: int = 3,
        court_unit: str = "",
        include_unapproved: bool = False,
        act_aliases: list[str] | None = None,
    ) -> list[tuple[str, float]]:
        fts_q = _safe_fts_query(
            query,
            exclude_act_title_words=bool(act_aliases),
            max_tokens=6 if act_aliases else 8,
        )
        if not fts_q:
            return []
        with self._lock:
            if act_aliases:
                doc_ids = self._doc_ids_for_acts(act_aliases, include_unapproved)
                if not doc_ids:
                    return []
                placeholders = ",".join("?" for _ in doc_ids)
                sql = f"""
                    SELECT chunk_id, bm25(chunks_fts, 0.0, 0.0, 5.0, 8.0, 8.0, 1.0) AS score
                    FROM chunks_fts
                    WHERE chunks_fts MATCH ? AND doc_id IN ({placeholders})
                    ORDER BY score ASC
                    LIMIT ?
                """
                params: tuple[Any, ...] = (fts_q, *doc_ids, limit * 2)
            else:
                sql = """
                    SELECT chunk_id, bm25(chunks_fts, 0.0, 0.0, 5.0, 8.0, 8.0, 1.0) AS score
                    FROM chunks_fts
                    WHERE chunks_fts MATCH ?
                    ORDER BY score ASC
                    LIMIT ?
                """
                params = (fts_q, limit * 2)
            try:
                rows = self._conn.execute(sql, params).fetchall()
                return [(str(r["chunk_id"]), float(-r["score"])) for r in rows]
            except sqlite3.OperationalError:
                return []

    def exact_provision_lookup(
        self,
        act_alias: str,
        number: str,
        *,
        limit: int = 24,
        max_rank: int = 3,
        court_unit: str = "",
        include_unapproved: bool = False,
        preferred_language: str = "en",
        heading_hint: str = "",
    ) -> list[str]:
        if not number:
            return []
        allowed_classes = [c for c, r in [("INTERNAL", 1), ("RESTRICTED", 2), ("CONFIDENTIAL", 3)] if r <= max_rank]
        if not allowed_classes:
            return []
        placeholders = ",".join("?" for _ in allowed_classes)
        approval_clause = "1=1" if include_unapproved else "d.approval_status = 'approved'"
        court_clause = "1=1" if not court_unit else "(d.court_unit = '*' OR d.court_unit = ?)"

        num_clean = number.strip().upper()
        # Match section_number OR article_number (case-insensitive)
        params: list[Any] = []
        act_clause = "1=1"
        if act_alias:
            act_clause = "c.act_alias = ?"
            params.append(act_alias)
        params.extend([num_clean, num_clean])
        params.extend(allowed_classes)
        if court_unit:
            params.append(court_unit)
        params.append(preferred_language)
        if heading_hint:
            order_hint_sql = "CASE WHEN UPPER(c.heading_hierarchy) LIKE ? THEN 0 ELSE 1 END,"
            params.append(f"%{heading_hint.upper()}%")
        else:
            order_hint_sql = ""
        params.append(limit)
        sql = f"""
            SELECT c.chunk_id
            FROM document_chunks c
            JOIN knowledge_documents d ON d.doc_id = c.doc_id
            WHERE {act_clause}
              AND (UPPER(c.section_number) = ? OR UPPER(c.article_number) = ?)
              AND d.is_duplicate = 0
              AND {approval_clause}
              AND d.access_classification IN ({placeholders})
              AND {court_clause}
            ORDER BY
              CASE WHEN d.language = ? THEN 0 ELSE 1 END,
              {order_hint_sql}
              CASE WHEN c.parent_chunk_id IS NULL THEN 0 ELSE 1 END,
              COALESCE(c.page_start, 99999) ASC,
              length(c.content) DESC
            LIMIT ?
        """
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            return [str(r["chunk_id"]) for r in rows]

    def get_chunks_with_docs(self, chunk_ids: list[str]) -> dict[str, dict[str, Any]]:
        if not chunk_ids:
            return {}
        placeholders = ",".join("?" for _ in chunk_ids)
        sql = f"""
            SELECT c.*, d.title AS doc_title, d.category AS doc_category,
                   d.document_type AS doc_type, d.extraction_quality AS doc_quality,
                   d.source_url AS doc_source_url, d.approval_status AS doc_approval,
                   d.language AS doc_language, d.is_duplicate AS doc_is_duplicate
            FROM document_chunks c
            JOIN knowledge_documents d ON d.doc_id = c.doc_id
            WHERE c.chunk_id IN ({placeholders})
        """
        with self._lock:
            rows = self._conn.execute(sql, chunk_ids).fetchall()
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            d = dict(r)
            d["quality_flags"] = json.loads(d["quality_flags"] or "[]")
            out[str(d["chunk_id"])] = d
        return out

    def get_doc_chunks(self, doc_id: str, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT chunk_id, doc_id, chunk_level, section_number, article_number, heading_hierarchy, page_start, page_end, token_estimate, content FROM document_chunks WHERE doc_id = ? ORDER BY chunk_id ASC LIMIT ? OFFSET ?",
                (doc_id, limit, offset),
            ).fetchall()
            return [dict(r) for r in rows]

    def save_citations(self, conversation_id: str, message_id: str, citations: list[dict[str, Any]], validated_ids: set[str]) -> None:
        if not citations:
            return
        now = _utc_now()
        with self._lock:
            self._conn.executemany(
                """
                INSERT INTO citation_references(id, conversation_id, message_id, citation_label, doc_id, chunk_id,
                    page_start, page_end, section_number, excerpt, validated, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                [
                    (
                        str(uuid.uuid4()), conversation_id, message_id,
                        c.get("citation_id", ""), c.get("doc_id", ""), c.get("chunk_id"),
                        c.get("page_start"), c.get("page_end"), c.get("provision", ""),
                        c.get("excerpt", "")[:400], 1 if c.get("citation_id") in validated_ids else 0, now,
                    )
                    for c in citations
                ],
            )
            self._conn.commit()

    def get_stats(self) -> dict[str, Any]:
        with self._lock:
            doc_total = self._conn.execute("SELECT COUNT(*) FROM knowledge_documents").fetchone()[0]
            by_approval = {r[0]: r[1] for r in self._conn.execute("SELECT approval_status, COUNT(*) FROM knowledge_documents GROUP BY approval_status").fetchall()}
            by_quality = {r[0]: r[1] for r in self._conn.execute("SELECT extraction_quality, COUNT(*) FROM knowledge_documents GROUP BY extraction_quality").fetchall()}
            dups = self._conn.execute("SELECT COUNT(*) FROM knowledge_documents WHERE is_duplicate=1").fetchone()[0]
            chunks_total = self._conn.execute("SELECT COUNT(*) FROM document_chunks").fetchone()[0]
            pages_total = self._conn.execute("SELECT COALESCE(SUM(page_count),0) FROM knowledge_documents").fetchone()[0]
            return {
                "corpus_version": self.get_corpus_version(),
                "documents_total": doc_total,
                "duplicates": dups,
                "chunks_total": chunks_total,
                "pages_total": pages_total,
                "by_approval": by_approval,
                "by_quality": by_quality,
            }
