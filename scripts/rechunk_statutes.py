"""Re-chunk specified approved statutes with the upgraded chunker and sync their BGE-small vectors."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(str(ROOT))

from app.knowledge.chunker import chunk_document
from app.knowledge.config import get_rag_settings
from app.knowledge.embeddings import OnnxBgeEmbedder, format_embedding_text
from app.knowledge.models import KnowledgeDocument
from app.knowledge.quality import extract_pdf_full
from app.knowledge.store import SQLiteKnowledgeStore


def count_stats(store: SQLiteKnowledgeStore, doc_id: str) -> tuple[int, int, int]:
    total = store._conn.execute("SELECT COUNT(*) FROM document_chunks WHERE doc_id=?", (doc_id,)).fetchone()[0]
    fn = store._conn.execute(
        """
        SELECT COUNT(*) FROM document_chunks
        WHERE doc_id=? AND section_number!='' AND length(content)<260
          AND (lower(content) LIKE '%subs. by%' OR lower(content) LIKE '%ins. by%'
               OR lower(content) LIKE '%omitted by%' OR lower(content) LIKE '%rep. by%')
        """,
        (doc_id,),
    ).fetchone()[0]
    empty = store._conn.execute(
        "SELECT COUNT(*) FROM document_chunks WHERE doc_id=? AND section_number='' AND article_number=''",
        (doc_id,),
    ).fetchone()[0]
    return total, fn, empty


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--doc-ids", default="JUDI-00106,JUDI-00104,JUDI-00038")
    parser.add_argument("--max-length", type=int, default=256)
    args = parser.parse_args()
    target_ids = [x.strip() for x in args.doc_ids.split(",") if x.strip()]

    settings = get_rag_settings()
    store = SQLiteKnowledgeStore(settings.sqlite_path)
    t0 = time.perf_counter()
    rechunked_ids: list[str] = []

    for doc_id in target_ids:
        row = store._conn.execute("SELECT * FROM knowledge_documents WHERE doc_id=?", (doc_id,)).fetchone()
        if not row:
            print(f"[SKIP] {doc_id} not found")
            continue
        d = dict(row)
        pdf_path = settings.corpus_root / d["original_rel_path"]
        if not pdf_path.exists():
            print(f"[SKIP] {doc_id} PDF missing: {d['original_rel_path']}")
            continue

        b_tot, b_fn, b_emp = count_stats(store, doc_id)
        res = extract_pdf_full(pdf_path, language_hint=d["language"], attempt_ocr=False)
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
            original_rel_path=d["original_rel_path"],
            sha256=d["sha256"],
            file_size_bytes=int(d["file_size_bytes"]),
            page_count=res.page_count or int(d["page_count"]),
            language=res.language or d["language"],
            extraction_quality=res.extraction_quality,
            ocr_status=res.ocr_status,
            ocr_confidence=d["ocr_confidence"],
            is_duplicate=bool(d["is_duplicate"]),
            court_unit=d["court_unit"],
            section_scope=d["section_scope"],
            access_classification=d["access_classification"],
            approval_status="approved",
            current_version=int(d["current_version"]) + 1,
            pipeline_version="2.3.0-p0",
            quality_flags=[],
        )
        chunks = chunk_document(
            doc_obj,
            res.pages,
            target_tokens=settings.chunk_target_tokens,
            max_tokens=settings.chunk_max_tokens,
            min_tokens=settings.chunk_min_tokens,
            overlap_tokens=settings.chunk_overlap_tokens,
        )
        store.upsert_document(doc_obj, chunks, res.total_chars, "P0 re-chunk: footnote filter + inline section regex")
        a_tot, a_fn, a_emp = count_stats(store, doc_id)
        rechunked_ids.append(doc_id)
        print(
            f"[OK] {doc_id} ({d['title'][:40]}): "
            f"chunks {b_tot}->{a_tot} | footnote_tagged {b_fn}->{a_fn} | empty_num {b_emp}->{a_emp}",
            flush=True,
        )

    if rechunked_ids:
        store.bump_corpus_version()
        # Replace ONLY these docs' vectors in embeddings_bge.npy (keep all other ~67,000 vectors untouched!)
        existing_ids: list[str] = json.loads(settings.onnx_chunk_ids_path.read_text(encoding="utf-8"))
        existing_mat = np.load(str(settings.onnx_embeddings_path))
        prefixes = tuple(f"{did}-" for did in rechunked_ids)
        keep_idx = [i for i, cid in enumerate(existing_ids) if not cid.startswith(prefixes)]
        kept_ids = [existing_ids[i] for i in keep_idx]
        kept_mat = existing_mat[keep_idx]

        ph = ",".join("?" for _ in rechunked_ids)
        rows = store._conn.execute(
            f"""
            SELECT c.chunk_id, d.title, d.jurisdiction, c.act_alias,
                   c.section_number, c.article_number, c.heading_hierarchy, c.content
            FROM document_chunks c
            JOIN knowledge_documents d ON d.doc_id = c.doc_id
            WHERE c.doc_id IN ({ph}) AND d.approval_status='approved' AND d.is_duplicate=0
            ORDER BY c.chunk_id ASC
            """,
            rechunked_ids,
        ).fetchall()
        new_ids = [str(r["chunk_id"]) for r in rows]
        new_texts = [
            format_embedding_text(
                str(r["title"] or ""),
                str(r["heading_hierarchy"] or ""),
                str(r["content"] or ""),
                act_alias=str(r["act_alias"] or ""),
                jurisdiction=str(r["jurisdiction"] or ""),
                section_number=str(r["section_number"] or ""),
                article_number=str(r["article_number"] or ""),
                max_content_chars=1800,
            )
            for r in rows
        ]
        embedder = OnnxBgeEmbedder(settings.onnx_model_dir, max_length=256, intra_op_threads=8)
        new_mat = np.zeros((len(new_texts), existing_mat.shape[1]), dtype=np.float16)
        bs = 16
        for i in range(0, len(new_texts), bs):
            vecs = embedder.encode_batch(new_texts[i : i + bs])
            new_mat[i : i + len(vecs)] = vecs.astype(np.float16)

        merged_mat = np.vstack([kept_mat, new_mat])
        merged_ids = kept_ids + new_ids
        OnnxBgeEmbedder.save_index(settings.onnx_embeddings_path, settings.onnx_chunk_ids_path, merged_ids, merged_mat)
        print(f"Synced BGE index: dropped {len(existing_ids)-len(kept_ids)} stale -> added {len(new_ids)} clean vectors (total {len(merged_ids):,}) in {time.perf_counter()-t0:.1f}s", flush=True)

    store.close()


if __name__ == "__main__":
    main()
