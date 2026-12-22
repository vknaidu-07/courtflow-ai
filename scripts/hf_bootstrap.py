"""Zero-cost startup bootstrap for Hugging Face Spaces.

Downloads prebuilt JUDI RAG index & PDFs from a private Hugging Face Dataset repo
only when not already present on disk. Skips cleanly if HF_DATASET_REPO is unset.
"""

from __future__ import annotations

import os
from pathlib import Path


def main() -> None:
    dataset_repo = os.getenv("HF_DATASET_REPO", "").strip()
    token = os.getenv("HF_TOKEN", "").strip() or None
    if not dataset_repo:
        print("[hf_bootstrap] HF_DATASET_REPO not set; skipping remote dataset sync.")
        return

    rag_dir = Path(os.getenv("RAG_STORAGE_DIR", "/data/knowledge"))
    corpus_dir = Path(os.getenv("JUDI_CORPUS_ROOT", "/data/judi_files"))
    rag_dir.mkdir(parents=True, exist_ok=True)
    corpus_dir.mkdir(parents=True, exist_ok=True)

    sentinel = rag_dir / "courtflow_rag.sqlite"
    if sentinel.exists() and sentinel.stat().st_size > 1_000_000:
        print("[hf_bootstrap] RAG index already present; skipping download.")
        return

    from huggingface_hub import snapshot_download

    print(f"[hf_bootstrap] Downloading knowledge index from private HF Dataset: {dataset_repo}...")
    snapshot_download(
        repo_id=dataset_repo,
        repo_type="dataset",
        local_dir="/data",
        token=token,
        allow_patterns=["knowledge/*", "judi_files/**"],
    )
    print("[hf_bootstrap] Bootstrap complete.")


if __name__ == "__main__":
    main()
