from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RAGSettings:
    corpus_root: Path = Path(os.getenv("JUDI_CORPUS_ROOT", r"C:\Users\kushw\Desktop\judi files"))
    storage_dir: Path = Path(os.getenv("RAG_STORAGE_DIR", "storage/knowledge"))
    sqlite_path: Path = Path(os.getenv("RAG_SQLITE_PATH", "storage/knowledge/courtflow_rag.sqlite"))
    embeddings_path: Path = Path(os.getenv("RAG_EMBEDDINGS_PATH", "storage/knowledge/embeddings.npz"))
    vectorizer_path: Path = Path(os.getenv("RAG_VECTORIZER_PATH", "storage/knowledge/vectorizer.pkl"))
    onnx_model_dir: Path = Path(os.getenv("RAG_ONNX_MODEL_DIR", "storage/knowledge/models/bge-small-en-v1.5"))
    onnx_embeddings_path: Path = Path(os.getenv("RAG_ONNX_EMBEDDINGS_PATH", "storage/knowledge/embeddings_bge.npy"))
    onnx_chunk_ids_path: Path = Path(os.getenv("RAG_ONNX_CHUNK_IDS_PATH", "storage/knowledge/chunk_ids_bge.json"))
    pipeline_version: str = "2.1.0"

    # Chunking parameters (configurable & tunable)
    chunk_target_tokens: int = int(os.getenv("RAG_CHUNK_TARGET_TOKENS", "550"))
    chunk_max_tokens: int = int(os.getenv("RAG_CHUNK_MAX_TOKENS", "850"))
    chunk_min_tokens: int = int(os.getenv("RAG_CHUNK_MIN_TOKENS", "60"))
    chunk_overlap_tokens: int = int(os.getenv("RAG_CHUNK_OVERLAP_TOKENS", "80"))

    # Retrieval parameters (configurable & tunable)
    fts_candidates: int = int(os.getenv("RAG_FTS_CANDIDATES", "40"))
    vector_candidates: int = int(os.getenv("RAG_VEC_CANDIDATES", "60"))
    final_evidence_count: int = int(os.getenv("RAG_FINAL_EVIDENCE", "6"))
    rrf_k: int = int(os.getenv("RAG_RRF_K", "60"))
    embedding_dims: int = int(os.getenv("RAG_EMBEDDING_DIMS", "256"))
    cache_ttl_seconds: int = int(os.getenv("RAG_CACHE_TTL_SEC", "120"))
    cache_max_entries: int = int(os.getenv("RAG_CACHE_MAX_ENTRIES", "256"))

    # Two-stage local ONNX cross-encoder reranker (optional; auto-enabled when model exists)
    reranker_model_dir: Path = Path(os.getenv("RAG_RERANKER_MODEL_DIR", "storage/knowledge/models/ms-marco-MiniLM-L-6-v2"))
    reranker_enabled: str = os.getenv("RAG_RERANKER_ENABLED", "auto")
    reranker_top_n: int = int(os.getenv("RAG_RERANKER_TOP_N", "20"))
    reranker_abstain_logit: float = float(os.getenv("RAG_RERANKER_ABSTAIN_LOGIT", "-9.1"))

    # P3: Optional sentence-level LLM entailment judge (fast deterministic entailment always runs)
    entailment_judge_enabled: bool = os.getenv("RAG_ENTAILMENT_JUDGE", "false").lower() == "true"
    entailment_max_claims: int = int(os.getenv("RAG_ENTAILMENT_MAX_CLAIMS", "12"))

    # Local LLM configuration (Ollama default for offline/private mode)
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
    allow_external_llm_for_rag: bool = os.getenv("RAG_ALLOW_EXTERNAL_LLM", "false").lower() == "true"

    # Embedding backend: "auto" (prefers local ONNX BGE-small INT8, falls back to tfidf_lsa),
    # "onnx_bge", or "tfidf_lsa" — always 100% local with zero external data egress.
    embedding_backend: str = os.getenv("RAG_EMBEDDING_BACKEND", "auto")
    # Low-RAM memory-mapped float16 vectors (recommended on 512 MB hosts like Render Free)
    mmap_embeddings: bool = os.getenv("RAG_MMAP_EMBEDDINGS", "false").lower() == "true"
    # Optional private Hugging Face Dataset repo for on-demand PDF streaming
    hf_dataset_repo: str = os.getenv("HF_DATASET_REPO", "").strip()
    hf_token: str = os.getenv("HF_TOKEN", "").strip()


def get_rag_settings() -> RAGSettings:
    return RAGSettings()
