"""Zero-cost startup bootstrap for Render Free / Hugging Face Spaces.

Downloads the prebuilt active JUDI RAG index (SQLite + INT8 ONNX BGE-small,
plus optional MS-MARCO cross-encoder and PDFs) from a private Hugging Face
Dataset repo only when not already complete on disk.

Env flags:
  - HF_DATASET_REPO: e.g. kushwanthkrishna/courtflowai-data
  - HF_TOKEN: Read token for private dataset
  - HF_BOOTSTRAP_SKIP_PDFS=true: skip downloading 1.12 GB PDFs at boot (Render Free
    streams single PDFs on demand via /knowledge/sources/{doc_id}/pdf).
  - RAG_RERANKER_ENABLED=false: skip downloading the 23 MB cross-encoder model.
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_REQUIRED_REL_PATHS = [
    "courtflow_rag.sqlite",
    "embeddings_bge.npy",
    "chunk_ids_bge.json",
    "models/bge-small-en-v1.5/onnx/model_quantized.onnx",
    "models/bge-small-en-v1.5/tokenizer.json",
]

RERANKER_REL_PATHS = [
    "models/ms-marco-MiniLM-L-6-v2/onnx/model_quantized.onnx",
    "models/ms-marco-MiniLM-L-6-v2/tokenizer.json",
]


def _required_paths(include_reranker: bool) -> list[str]:
    return BASE_REQUIRED_REL_PATHS + (RERANKER_REL_PATHS if include_reranker else [])


def _is_index_complete(rag_dir: Path, required: list[str]) -> bool:
    for rel in required:
        p = rag_dir / rel
        if not p.exists() or p.stat().st_size == 0:
            return False
    return (rag_dir / "courtflow_rag.sqlite").stat().st_size > 1_000_000


def main() -> None:
    dataset_repo = os.getenv("HF_DATASET_REPO", "").strip()
    token = os.getenv("HF_TOKEN", "").strip() or None
    if not dataset_repo:
        print("[hf_bootstrap] HF_DATASET_REPO not set; skipping remote dataset sync.")
        return

    skip_pdfs = os.getenv("HF_BOOTSTRAP_SKIP_PDFS", "false").lower() in ("true", "1", "yes")
    rr_mode = os.getenv("RAG_RERANKER_ENABLED", "auto").lower()
    include_reranker = rr_mode not in ("false", "0", "no", "off")
    required = _required_paths(include_reranker)

    rag_dir = Path(os.getenv("RAG_STORAGE_DIR", "/data/knowledge"))
    corpus_dir = Path(os.getenv("JUDI_CORPUS_ROOT", "/data/judi_files"))
    data_root = rag_dir.parent
    rag_dir.mkdir(parents=True, exist_ok=True)
    corpus_dir.mkdir(parents=True, exist_ok=True)

    has_pdfs = skip_pdfs or any(corpus_dir.rglob("*.pdf"))
    if _is_index_complete(rag_dir, required) and has_pdfs:
        print("[hf_bootstrap] Active RAG index already present; skipping download.")
        return

    from huggingface_hub import snapshot_download

    allow_patterns = ["knowledge/**"] if skip_pdfs else ["knowledge/**", "judi_files/**"]
    ignore_patterns = [
        "knowledge/vectorizer.pkl",
        "knowledge/embeddings.npz",
        "knowledge/courtflow_users.sqlite*",
        "knowledge/*.sqlite-shm",
        "knowledge/*.sqlite-wal",
        "knowledge/**/.cache/**",
    ]
    if not include_reranker:
        ignore_patterns.append("knowledge/models/ms-marco-MiniLM-L-6-v2/**")

    print(
        f"[hf_bootstrap] Downloading bundle from {dataset_repo} "
        f"(skip_pdfs={skip_pdfs}, include_reranker={include_reranker})...",
        flush=True,
    )
    snapshot_download(
        repo_id=dataset_repo,
        repo_type="dataset",
        local_dir=str(data_root),
        token=token,
        allow_patterns=allow_patterns,
        ignore_patterns=ignore_patterns,
    )

    missing = [rel for rel in required if not (rag_dir / rel).exists()]
    if missing:
        raise RuntimeError(f"[hf_bootstrap] Download finished but required files are missing: {missing}")

    pdf_count = 0 if skip_pdfs else sum(1 for _ in corpus_dir.rglob("*.pdf"))
    rag_mb = sum(p.stat().st_size for p in rag_dir.rglob("*") if p.is_file()) / (1024 * 1024)
    print(f"[hf_bootstrap] Bootstrap complete ({rag_mb:.1f} MB knowledge/models, {pdf_count} PDFs preloaded).", flush=True)


if __name__ == "__main__":
    main()
