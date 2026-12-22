"""Stage 4: Local Dense Embedding Engine (Zero External Data Egress)."""

from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize


class TfidfLsaEmbedder:
    """
    Fast, local, deterministic dense semantic embedder using word-level TF-IDF +
    TruncatedSVD (LSA), L2-normalized to unit vectors for cosine similarity.
    Runs completely offline with zero external API egress.
    """

    model_name = "local-tfidf-lsa-256"

    def __init__(self, dims: int = 256) -> None:
        self.dims = dims
        self.vectorizer = TfidfVectorizer(
            max_features=45000,
            ngram_range=(1, 2),
            min_df=2,
            max_df=0.85,
            sublinear_tf=True,
            strip_accents="unicode",
            token_pattern=r"(?u)\b[\w\-/]+\b",
        )
        self.svd: TruncatedSVD | None = None
        self.actual_dims = dims

    def fit_transform(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dims), dtype=np.float32)
        X = self.vectorizer.fit_transform(texts)
        n_comp = min(self.dims, max(2, min(X.shape[0] - 1, X.shape[1] - 1)))
        self.svd = TruncatedSVD(n_components=n_comp, random_state=42)
        Z = self.svd.fit_transform(X)
        Z = normalize(Z, norm="l2").astype(np.float32)
        self.actual_dims = Z.shape[1]
        return Z

    def transform_one(self, text: str) -> np.ndarray:
        if self.svd is None:
            raise RuntimeError("Embedder not fitted")
        X = self.vectorizer.transform([text])
        Z = self.svd.transform(X)
        return normalize(Z, norm="l2").astype(np.float32)[0]

    def save(self, vec_path: Path, emb_path: Path, chunk_ids: list[str], matrix: np.ndarray) -> None:
        vec_path.parent.mkdir(parents=True, exist_ok=True)
        with open(vec_path, "wb") as f:
            pickle.dump({"vectorizer": self.vectorizer, "svd": self.svd, "dims": self.actual_dims}, f)
        np.savez_compressed(
            str(emb_path),
            chunk_ids=np.array(chunk_ids, dtype=object),
            matrix=matrix.astype(np.float32),
        )

    @classmethod
    def load(cls, vec_path: Path, emb_path: Path) -> tuple[TfidfLsaEmbedder, list[str], np.ndarray]:
        with open(vec_path, "rb") as f:
            state = pickle.load(f)
        inst = cls(dims=int(state["dims"]))
        inst.vectorizer = state["vectorizer"]
        inst.svd = state["svd"]
        inst.actual_dims = int(state["dims"])
        data = np.load(str(emb_path), allow_pickle=True)
        chunk_ids = list(data["chunk_ids"].tolist())
        matrix = data["matrix"].astype(np.float32)
        return inst, chunk_ids, matrix
