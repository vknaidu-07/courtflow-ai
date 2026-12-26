"""Stage 4: Local Dense Embedding Engines (ONNX BGE-small INT8 + TF-IDF/LSA fallback, zero external egress)."""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def format_embedding_text(
    title: str,
    heading_hierarchy: str,
    content: str,
    *,
    act_alias: str = "",
    jurisdiction: str = "",
    section_number: str = "",
    article_number: str = "",
    max_content_chars: int = 1800,
) -> str:
    """Build a structured legal header + body string for dense semantic embeddings (P2)."""
    header_parts: list[str] = []
    if title:
        header_parts.append(f"Act: {title.strip()}" + (f" [{act_alias}]" if act_alias else ""))
    elif act_alias:
        header_parts.append(f"Act: {act_alias}")
    if jurisdiction:
        header_parts.append(f"Jurisdiction: {jurisdiction.strip()}")
    if section_number:
        header_parts.append(f"Section: {section_number.strip()}")
    elif article_number:
        header_parts.append(f"Article: {article_number.strip()}")
    if heading_hierarchy:
        header_parts.append(f"Path: {heading_hierarchy.strip()[:180]}")
    header = " | ".join(header_parts)
    body = (content or "").strip()[:max_content_chars]
    return f"{header}\n{body}" if header else body


class OnnxBgeEmbedder:
    """
    Fast, local, INT8-quantized neural dense embedder (e.g. Xenova/bge-small-en-v1.5)
    running purely on CPU via ONNX Runtime + HuggingFace tokenizers (no PyTorch needed).
    Produces L2-normalized 384-dim unit vectors with CLS pooling.
    Stores matrices as compact float16 .npy (49.7 MB for 67,915 chunks) and casts once
    to contiguous float32 in RAM for ~2-4 ms BLAS cosine search.
    """

    model_name = "onnx-bge-small-en-v1.5-int8"

    def __init__(
        self,
        model_dir: Path,
        *,
        max_length: int = 256,
        intra_op_threads: int = 8,
    ) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.model_dir = Path(model_dir)
        self.max_length = max_length
        tok_path = self.model_dir / "tokenizer.json"
        onnx_path = self.model_dir / "onnx" / "model_quantized.onnx"
        if not onnx_path.exists():
            onnx_path = self.model_dir / "onnx" / "model.onnx"
        if not tok_path.exists() or not onnx_path.exists():
            raise FileNotFoundError(f"ONNX BGE model files missing in {self.model_dir}")

        self.tokenizer = Tokenizer.from_file(str(tok_path))
        self.tokenizer.enable_truncation(max_length=max_length)
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

        so = ort.SessionOptions()
        so.intra_op_num_threads = max(1, intra_op_threads)
        so.inter_op_num_threads = 1
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(str(onnx_path), so, providers=["CPUExecutionProvider"])
        self._input_names = {i.name for i in self.session.get_inputs()}
        self.actual_dims = 384

    def encode_batch(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.actual_dims), dtype=np.float32)
        encs = self.tokenizer.encode_batch(texts)
        input_ids = np.array([e.ids for e in encs], dtype=np.int64)
        attn_mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
        feeds = {"input_ids": input_ids, "attention_mask": attn_mask}
        if "token_type_ids" in self._input_names:
            feeds["token_type_ids"] = np.zeros_like(input_ids, dtype=np.int64)
        hidden = self.session.run(None, feeds)[0]
        # BGE-v1.5 uses CLS token pooling + L2 normalization
        cls = hidden[:, 0, :].astype(np.float32)
        norms = np.linalg.norm(cls, axis=1, keepdims=True)
        vec = cls / np.maximum(norms, 1e-12)
        self.actual_dims = int(vec.shape[1])
        return vec

    def transform_one(self, text: str) -> np.ndarray:
        query_text = text if text.startswith(BGE_QUERY_PREFIX) else f"{BGE_QUERY_PREFIX}{text}"
        return self.encode_batch([query_text])[0]

    @staticmethod
    def save_index(emb_path: Path, ids_path: Path, chunk_ids: list[str], matrix: np.ndarray) -> None:
        emb_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_emb = emb_path.with_suffix(".tmp.npy")
        tmp_ids = ids_path.with_suffix(".tmp.json")
        np.save(str(tmp_emb), matrix.astype(np.float16))
        tmp_ids.write_text(json.dumps(chunk_ids), encoding="utf-8")
        tmp_emb.replace(emb_path)
        tmp_ids.replace(ids_path)

    @classmethod
    def load(
        cls,
        model_dir: Path,
        emb_path: Path,
        ids_path: Path,
        *,
        max_length: int = 256,
        intra_op_threads: int = 4,
        mmap: bool = False,
    ) -> tuple[OnnxBgeEmbedder, list[str], np.ndarray]:
        inst = cls(model_dir, max_length=max_length, intra_op_threads=intra_op_threads)
        if mmap:
            # Keep float16 matrix memory-mapped on disk (~2 MB RAM vs ~100 MB float32!)
            matrix = np.load(str(emb_path), mmap_mode="r")
        else:
            raw_mat = np.load(str(emb_path))
            matrix = np.ascontiguousarray(raw_mat, dtype=np.float32)
        chunk_ids = json.loads(ids_path.read_text(encoding="utf-8"))
        inst.actual_dims = int(matrix.shape[1]) if matrix.ndim == 2 and matrix.shape[1] else 384
        return inst, chunk_ids, matrix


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
