"""Run local ONNX RapidOCR on quarantined ocr_required JUDI PDFs, re-chunk, approve if clean, and append BGE embeddings."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import fitz
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(str(ROOT))

from app.knowledge.chunker import chunk_document
from app.knowledge.config import get_rag_settings
from app.knowledge.embeddings import OnnxBgeEmbedder
from app.knowledge.models import KnowledgeDocument
from app.knowledge.quality import ExtractedPage
from app.knowledge.store import SQLiteKnowledgeStore


def ocr_pdf(pdf_path: Path, ocr, *, max_pages: int = 30, dpi_scale: float = 1.5) -> tuple[list[ExtractedPage], float, int]:
    """Render pages with PyMuPDF and run RapidOCR (ONNX CPU). Returns (pages, avg_conf, total_chars)."""
    doc = fitz.open(str(pdf_path))
    n_pages = min(len(doc), max_pages)
    pages: list[ExtractedPage] = []
    confs: list[float] = []
    total_chars = 0
    mat = fitz.Matrix(dpi_scale, dpi_scale)

    for idx in range(n_pages):
        page = doc[idx]
        # Keep embedded digital text if a page already has plenty of clean characters
        raw_txt = (page.get_text("text") or "").strip()
        if len(raw_txt) >= 250:
            pages.append(ExtractedPage(idx + 1, raw_txt, len(raw_txt), False, False, 0))
            total_chars += len(raw_txt)
            confs.append(1.0)
            continue

        pix = page.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
        img_bytes = pix.tobytes("png")
        result, _ = ocr(img_bytes)
        lines: list[str] = []
        if result:
            for item in result:
                txt = str(item[1]).strip()
                conf = float(item[2])
                if txt and conf >= 0.45:
                    lines.append(txt)
                    confs.append(conf)
        joined = "\n".join(lines).strip()
        is_empty = len(joined) == 0
        is_scanned = len(joined) < 40
        pages.append(ExtractedPage(idx + 1, joined, len(joined), is_empty, is_scanned, 0))
        total_chars += len(joined)

    doc.close()
    avg_conf = sum(confs) / len(confs) if confs else 0.0
    return pages, avg_conf, total_chars


def append_bge_embeddings(settings, store: SQLiteKnowledgeStore, doc_ids: list[str]) -> int:
    if not doc_ids:
        return 0
    if not (settings.onnx_model_dir.exists() and settings.onnx_embeddings_path.exists() and settings.onnx_chunk_ids_path.exists()):
        print("ONNX BGE index missing; skipping embedding append.", flush=True)
        return 0

    existing_ids: list[str] = json.loads(settings.onnx_chunk_ids_path.read_text(encoding="utf-8"))
    existing_set = set(existing_ids)
    existing_mat = np.load(str(settings.onnx_embeddings_path))

    ph = ",".join("?" for _ in doc_ids)
    with store._lock:
        rows = store._conn.execute(
            f"""
            SELECT c.chunk_id, d.title, c.heading_hierarchy, c.content
            FROM document_chunks c
            JOIN knowledge_documents d ON d.doc_id = c.doc_id
            WHERE c.doc_id IN ({ph})
              AND d.approval_status = 'approved'
              AND d.is_duplicate = 0
            ORDER BY c.chunk_id ASC
            """,
            doc_ids,
        ).fetchall()

    new_pairs = [
        (str(r["chunk_id"]), f"{r['title']} {r['heading_hierarchy']}\n{r['content'][:1250]}")
        for r in rows
        if str(r["chunk_id"]) not in existing_set
    ]
    if not new_pairs:
        return 0

    embedder = OnnxBgeEmbedder(settings.onnx_model_dir, max_length=256, intra_op_threads=8)
    new_ids = [p[0] for p in new_pairs]
    new_texts = [p[1] for p in new_pairs]
    new_vecs = np.zeros((len(new_texts), existing_mat.shape[1]), dtype=np.float16)
    bs = 16
    for i in range(0, len(new_texts), bs):
        batch = new_texts[i : i + bs]
        vecs = embedder.encode_batch(batch)
        new_vecs[i : i + len(batch)] = vecs.astype(np.float16)

    merged_mat = np.vstack([existing_mat, new_vecs])
    merged_ids = existing_ids + new_ids
    OnnxBgeEmbedder.save_index(settings.onnx_embeddings_path, settings.onnx_chunk_ids_path, merged_ids, merged_mat)
    return len(new_ids)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--doc-ids", default="", help="Comma-separated doc IDs to OCR")
    parser.add_argument("--max-doc-pages", type=int, default=20, help="Only OCR PDFs with <= N pages")
    parser.add_argument("--limit", type=int, default=25, help="Max docs to process this run")
    parser.add_argument("--dpi-scale", type=float, default=1.5)
    parser.add_argument("--priority-first", action="store_true", help="Prioritize VC SOP / AP Rules / short circulars")
    args = parser.parse_args()

    from rapidocr_onnxruntime import RapidOCR

    settings = get_rag_settings()
    store = SQLiteKnowledgeStore(settings.sqlite_path)
    ocr = RapidOCR()

    if args.doc_ids.strip():
        target_ids = [x.strip() for x in args.doc_ids.split(",") if x.strip()]
        ph = ",".join("?" for _ in target_ids)
        rows = store._conn.execute(
            f"SELECT * FROM knowledge_documents WHERE doc_id IN ({ph})", target_ids
        ).fetchall()
    else:
        rows = store._conn.execute(
            """
            SELECT * FROM knowledge_documents
            WHERE (extraction_quality = 'ocr_required' OR approval_status = 'quarantined')
              AND is_duplicate = 0
              AND page_count > 0
              AND page_count <= ?
              AND doc_id NOT IN (SELECT DISTINCT doc_id FROM document_chunks)
            ORDER BY
              CASE WHEN doc_id IN ('JUDI-00315','JUDI-00209','JUDI-00313','JUDI-00280','JUDI-00283','JUDI-00390','JUDI-00377') THEN 0 ELSE 1 END,
              page_count ASC
            LIMIT ?
            """,
            (args.max_doc_pages, args.limit),
        ).fetchall()

    print(f"Queued {len(rows)} quarantined PDFs for local RapidOCR (ONNX CPU).", flush=True)
    updated_ids: list[str] = []
    skipped = 0
    failed = 0
    t0 = time.perf_counter()

    for r in rows:
        d = dict(r)
        doc_id = d["doc_id"]
        rel = d["original_rel_path"]
        pdf_path = settings.corpus_root / rel
        if not pdf_path.exists():
            print(f"  [SKIP] {doc_id} missing file: {rel}", flush=True)
            skipped += 1
            continue

        dt0 = time.perf_counter()
        try:
            pages, avg_conf, total_chars = ocr_pdf(pdf_path, ocr, max_pages=max(args.max_doc_pages, int(d["page_count"])), dpi_scale=args.dpi_scale)
        except Exception as e:
            print(f"  [FAIL] {doc_id}: {e}", flush=True)
            failed += 1
            continue

        dt = time.perf_counter() - dt0
        if total_chars < 150 or avg_conf < 0.60:
            print(f"  [KEEP-QUAR] {doc_id} ({d['page_count']}p, {total_chars} chars, conf={avg_conf:.2f}, {dt:.1f}s) | {d['title'][:55]}", flush=True)
            skipped += 1
            continue

        doc_obj = KnowledgeDocument(
            doc_id=doc_id,
            title=d["title"],
            document_type=d["document_type"],
            category=d["category"],
            legal_subject=d["legal_subject"],
            act_or_rule_name=d["act_or_rule_name"],
            act_number=d["act_number"],
            year=d["year"],
            jurisdiction=d["jurisdiction"],
            issuing_authority=d["issuing_authority"],
            publication_date=d["publication_date"],
            effective_date=d["effective_date"],
            amendment_date=d["amendment_date"],
            current_status=d["current_status"],
            source_portal=d["source_portal"],
            source_url=d["source_url"],
            original_rel_path=rel,
            sha256=d["sha256"],
            file_size_bytes=int(d["file_size_bytes"]),
            page_count=int(d["page_count"]),
            language=d["language"],
            extraction_quality="good" if avg_conf >= 0.72 else "partial",
            ocr_status="completed",
            ocr_confidence=round(avg_conf, 3),
            is_duplicate=False,
            court_unit=d["court_unit"],
            section_scope=d["section_scope"],
            access_classification=d["access_classification"],
            approval_status="approved",
            current_version=int(d["current_version"]) + 1,
            pipeline_version="2.2.0-ocr",
            quality_flags=["ocr_rapidocr_onnx"],
        )
        chunks = chunk_document(doc_obj, pages)
        store.upsert_document(doc_obj, chunks, total_chars, f"RapidOCR ONNX recovery ({total_chars} chars, conf={avg_conf:.2f})")
        updated_ids.append(doc_id)
        print(f"  [OK] {doc_id} ({d['page_count']}p -> {len(chunks)} chunks, {total_chars} chars, conf={avg_conf:.2f}, {dt:.1f}s) | {d['title'][:55]}", flush=True)

    if updated_ids:
        store.bump_corpus_version()
        added_vecs = append_bge_embeddings(settings, store, updated_ids)
        print(f"\nAppended {added_vecs:,} new BGE-small embeddings for {len(updated_ids)} OCR-recovered PDFs.", flush=True)
    else:
        added_vecs = 0

    print(f"SUMMARY: recovered={len(updated_ids)} skipped={skipped} failed={failed} new_vecs={added_vecs} elapsed={time.perf_counter()-t0:.1f}s", flush=True)
    store.close()


if __name__ == "__main__":
    main()
