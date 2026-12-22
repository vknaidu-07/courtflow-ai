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
    pipeline_version: str = "2.0.0"

    # Chunking parameters (configurable & tunable)
    chunk_target_tokens: int = int(os.getenv("RAG_CHUNK_TARGET_TOKENS", "550"))
    chunk_max_tokens: int = int(os.getenv("RAG_CHUNK_MAX_TOKENS", "850"))
    chunk_min_tokens: int = int(os.getenv("RAG_CHUNK_MIN_TOKENS", "60"))
    chunk_overlap_tokens: int = int(os.getenv("RAG_CHUNK_OVERLAP_TOKENS", "80"))

    # Retrieval parameters (configurable & tunable)
    fts_candidates: int = int(os.getenv("RAG_FTS_CANDIDATES", "30"))
    vector_candidates: int = int(os.getenv("RAG_VEC_CANDIDATES", "30"))
    final_evidence_count: int = int(os.getenv("RAG_FINAL_EVIDENCE", "6"))
    rrf_k: int = int(os.getenv("RAG_RRF_K", "60"))
    embedding_dims: int = int(os.getenv("RAG_EMBEDDING_DIMS", "256"))
    cache_ttl_seconds: int = int(os.getenv("RAG_CACHE_TTL_SEC", "120"))
    cache_max_entries: int = int(os.getenv("RAG_CACHE_MAX_ENTRIES", "256"))

    # Local LLM configuration (Ollama default for offline/private mode)
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
    allow_external_llm_for_rag: bool = os.getenv("RAG_ALLOW_EXTERNAL_LLM", "false").lower() == "true"

    # Embedding backend: "tfidf_lsa" (local, offline, zero egress)
    embedding_backend: str = os.getenv("RAG_EMBEDDING_BACKEND", "tfidf_lsa")


def get_rag_settings() -> RAGSettings:
    return RAGSettings()
