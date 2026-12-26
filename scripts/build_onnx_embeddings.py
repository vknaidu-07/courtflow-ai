"""Build resumable local INT8 ONNX BGE-small-en-v1.5 dense embeddings for all approved JUDI chunks."""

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

from app.knowledge.config import get_rag_settings
from app.knowledge.embeddings import OnnxBgeEmbedder
from app.knowledge.store import SQLiteKnowledgeStore


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--max-length", type=int, default=256)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--checkpoint-every", type=int, default=4096)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    settings = get_rag_settings()
    store = SQLiteKnowledgeStore(settings.sqlite_path)
    pairs = store.get_all_approved_chunks_for_embedding()
    store.close()
    total = len(pairs)
    print(f"Loaded {total:,} approved non-duplicate chunks.", flush=True)

    # Sort by text length for minimal padding waste inside each ONNX batch
    # (saves ~20-35% CPU time on variable-length legal chunks!)
    pairs_indexed = sorted(range(total), key=lambda i: len(pairs[i][1]))
    sorted_ids = [pairs[i][0] for i in pairs_indexed]
    # Store structured-header embedding texts (P2); keep 1800 chars before tokenization cap
    sorted_texts = [pairs[i][1][:1800] for i in pairs_indexed]

    emb_out = settings.onnx_embeddings_path
    ids_out = settings.onnx_chunk_ids_path
    ckpt_mat = emb_out.with_suffix(".ckpt.npy")
    ckpt_meta = emb_out.with_suffix(".ckpt.json")

    start_idx = 0
    matrix = np.zeros((total, 384), dtype=np.float16)

    if not args.force and ckpt_mat.exists() and ckpt_meta.exists():
        try:
            meta = json.loads(ckpt_meta.read_text(encoding="utf-8"))
            if meta.get("total") == total and meta.get("max_length") == args.max_length:
                matrix = np.load(str(ckpt_mat))
                start_idx = int(meta.get("done", 0))
                print(f"Resuming from checkpoint at {start_idx:,}/{total:,}.", flush=True)
        except Exception:
            start_idx = 0

    embedder = OnnxBgeEmbedder(
        settings.onnx_model_dir,
        max_length=args.max_length,
        intra_op_threads=args.threads,
    )

    t0 = time.perf_counter()
    bs = args.batch_size
    last_ckpt = start_idx
    for i in range(start_idx, total, bs):
        batch = sorted_texts[i : i + bs]
        vecs = embedder.encode_batch(batch)
        matrix[i : i + len(batch)] = vecs.astype(np.float16)
        done = i + len(batch)
        if done - last_ckpt >= args.checkpoint_every or done >= total:
            elapsed = time.perf_counter() - t0
            session_done = done - start_idx
            cps = session_done / max(elapsed, 1e-6)
            eta_min = (total - done) / max(cps, 1e-6) / 60.0
            print(
                f"Progress: {done:,}/{total:,} ({100*done/total:5.1f}%) | "
                f"{cps:5.1f} chunks/s | ETA {eta_min:4.1f} min",
                flush=True,
            )
            np.save(str(ckpt_mat), matrix)
            ckpt_meta.write_text(
                json.dumps({"total": total, "done": done, "max_length": args.max_length}),
                encoding="utf-8",
            )
            last_ckpt = done

    # Store final index atomically in compact float16 .npy + chunk_ids JSON
    OnnxBgeEmbedder.save_index(emb_out, ids_out, sorted_ids, matrix)
    for tmp in (ckpt_mat, ckpt_meta):
        if tmp.exists():
            tmp.unlink()

    size_mb = emb_out.stat().st_size / (1024 * 1024)
    total_min = (time.perf_counter() - t0) / 60.0
    print(f"DONE! Saved {emb_out.name} ({size_mb:.2f} MB, {total:,} x {matrix.shape[1]} float16) in {total_min:.1f} min.", flush=True)


if __name__ == "__main__":
    main()
