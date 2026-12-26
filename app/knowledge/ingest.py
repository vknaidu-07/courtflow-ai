"""Repeatable, incremental offline ingestion pipeline for the JUDI legal corpus."""

from __future__ import annotations

import logging
import time
from typing import Any

from app.knowledge.chunker import chunk_document
from app.knowledge.config import RAGSettings
from app.knowledge.embeddings import TfidfLsaEmbedder
from app.knowledge.quality import extract_pdf_full, load_judi_catalog
from app.knowledge.store import SQLiteKnowledgeStore

logger = logging.getLogger("courtflow.rag.ingest")


def run_ingestion(
    store: SQLiteKnowledgeStore,
    settings: RAGSettings,
    *,
    started_by: str = "system_cli",
    limit: int | None = None,
    force: bool = False,
    rebuild_embeddings: bool = True,
    attempt_ocr: bool = False,
    doc_ids_filter: set[str] | None = None,
) -> dict[str, Any]:
    """
    Incremental offline ingestion:
      1. Load & validate JUDI_Master_Index.csv against disk (SHA-256 + duplicate links).
      2. Skip unchanged documents (matching sha256 + pipeline_version) unless force=True.
      3. Re-extract ALL pages directly from original PDFs (NO 200-page cap -> fixes all 28 truncated docs).
      4. Quarantine OCR-required / corrupt / duplicate files from reliable approved index.
      5. Run structure-aware legal chunking (parent-child + exact page_start/page_end).
      6. Batch-write documents, versions, chunks, and FTS5 index to store.
      7. Build & persist local L2-normalized dense embeddings (zero external egress).
    """
    t0 = time.perf_counter()
    docs, validation_issues = load_judi_catalog(settings.corpus_root)
    if doc_ids_filter:
        docs = [d for d in docs if d.doc_id in doc_ids_filter]
    if limit is not None and limit > 0:
        docs = docs[:limit]

    job_id = store.create_job(started_by, settings.pipeline_version, len(docs))
    stats: dict[str, Any] = {
        "job_id": job_id,
        "docs_total": len(docs),
        "processed": 0,
        "skipped": 0,
        "failed": 0,
        "ocr_required": 0,
        "duplicates": 0,
        "reextracted_previously_truncated": 0,
        "chunks_written": 0,
        "pages_extracted": 0,
        "validation_issues": len(validation_issues),
        "errors": [],
    }

    try:
        for i, doc in enumerate(docs, start=1):
            if doc.is_duplicate:
                stats["duplicates"] += 1

            existing = store.get_doc_hash_info(doc.doc_id)
            if (
                not force
                and existing is not None
                and existing[0] == doc.sha256
                and existing[1] == settings.pipeline_version
            ):
                stats["skipped"] += 1
                continue

            if existing is not None:
                doc.current_version = existing[2] + 1

            full_path = settings.corpus_root / doc.original_rel_path
            was_truncated = any("catalog_marked_truncated" in f for f in doc.quality_flags)

            # Skip full re-extraction of exact duplicates to save compute; still record metadata
            if doc.is_duplicate:
                doc.extraction_quality = "good" if doc.ocr_status != "required" else "ocr_required"
                doc.approval_status = "quarantined"
                store.upsert_document(doc, [], 0, change_summary=f"Duplicate linked to {doc.duplicate_of_doc_id}")
                stats["processed"] += 1
                continue

            res = extract_pdf_full(full_path, language_hint=doc.language, attempt_ocr=attempt_ocr)
            doc.page_count = res.page_count or doc.page_count
            doc.language = res.language or doc.language
            doc.extraction_quality = res.extraction_quality
            doc.ocr_status = res.ocr_status
            doc.ocr_confidence = res.ocr_confidence
            doc.pipeline_version = settings.pipeline_version
            for fl in res.quality_flags:
                if fl not in doc.quality_flags:
                    doc.quality_flags.append(fl)

            if res.extraction_quality == "failed":
                doc.approval_status = "quarantined"
                stats["failed"] += 1
                stats["errors"].append({"doc_id": doc.doc_id, "error": res.error})
                store.upsert_document(doc, [], 0, change_summary=f"Extraction failed: {res.error}")
                continue

            if res.extraction_quality == "ocr_required":
                doc.approval_status = "quarantined"
                stats["ocr_required"] += 1
                store.upsert_document(doc, [], res.total_chars, change_summary="Flagged for OCR; quarantined from reliable index")
                stats["processed"] += 1
                stats["pages_extracted"] += res.page_count
                continue

            if was_truncated:
                stats["reextracted_previously_truncated"] += 1
                doc.quality_flags.append("reextracted_full_no_cap")

            # Structure-aware legal chunking (only good/partial readable documents)
            chunks = chunk_document(
                doc,
                res.pages,
                target_tokens=settings.chunk_target_tokens,
                max_tokens=settings.chunk_max_tokens,
                min_tokens=settings.chunk_min_tokens,
                overlap_tokens=settings.chunk_overlap_tokens,
            )
            doc.approval_status = "approved" if chunks else "quarantined"
            change_note = f"Ingested {res.page_count}p -> {len(chunks)} chunks (quality={res.extraction_quality})"
            store.upsert_document(doc, chunks, res.total_chars, change_summary=change_note)

            stats["processed"] += 1
            stats["pages_extracted"] += res.page_count
            stats["chunks_written"] += len(chunks)
            if i % 25 == 0 or i == len(docs):
                print(
                    f"[ingest] {i}/{len(docs)} | processed={stats['processed']} "
                    f"skipped={stats['skipped']} ocr={stats['ocr_required']} "
                    f"chunks={stats['chunks_written']} pages={stats['pages_extracted']}"
                )

        # Note: active semantic search uses ONNX BGE-small (storage/knowledge/embeddings_bge.npy).
        # Rebuild legacy TF-IDF+LSA only when explicitly configured; keep BGE refresh hint in stats.
        emb_ms = 0.0
        if rebuild_embeddings and settings.embedding_backend.lower() == "tfidf_lsa":
            if stats["processed"] > 0 or not settings.embeddings_path.exists():
                t_emb = time.perf_counter()
                pairs = store.get_all_approved_chunks_for_embedding()
                if len(pairs) >= 10:
                    cids = [p[0] for p in pairs]
                    texts = [p[1] for p in pairs]
                    print(f"[ingest] Building local {settings.embedding_dims}-dim TF-IDF+LSA embeddings for {len(texts)} chunks...")
                    embedder = TfidfLsaEmbedder(dims=settings.embedding_dims)
                    matrix = embedder.fit_transform(texts)
                    embedder.save(settings.vectorizer_path, settings.embeddings_path, cids, matrix)
                    emb_ms = (time.perf_counter() - t_emb) * 1000
                    stats["embeddings_count"] = len(cids)
                    stats["embeddings_dims"] = int(matrix.shape[1])
                    stats["embedding_build_ms"] = round(emb_ms, 1)
                    stats["embedding_throughput_chunks_per_sec"] = round(len(cids) / max(emb_ms / 1000.0, 0.001), 1)
                    print(f"[ingest] Saved embeddings: {matrix.shape} in {emb_ms/1000:.2f}s")
        elif rebuild_embeddings and stats["processed"] > 0:
            stats["onnx_bge_refresh_command"] = "python scripts/rechunk_statutes.py --doc-ids <UPDATED_IDS> (or scripts/build_onnx_embeddings.py for full rebuild)"

        corpus_ver = store.bump_corpus_version()
        stats["corpus_version"] = corpus_ver
        stats["total_elapsed_sec"] = round(time.perf_counter() - t0, 2)
        status = "partial" if stats["failed"] > 0 else "completed"
        store.finish_job(job_id, status, stats, error_summary=f"{stats['failed']} failed" if stats["failed"] else "")
        return stats
    except Exception as exc:
        stats["total_elapsed_sec"] = round(time.perf_counter() - t0, 2)
        store.finish_job(job_id, "failed", stats, error_summary=str(exc)[:300])
        raise
