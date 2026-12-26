"""Local INT8 ONNX Cross-Encoder Reranker (zero PyTorch, zero external egress)."""

from __future__ import annotations

from pathlib import Path
import re

import numpy as np

_WORD_RE = re.compile(r"[a-z0-9]{3,}")
_CLAUSE_HINT_RE = re.compile(r"\b(?:provided\s+that|explanation|exception|notwithstanding|unless|proviso|illustration)\b", re.IGNORECASE)
_STOP = {
    "the", "and", "for", "that", "this", "with", "from", "what", "which", "who",
    "when", "where", "how", "why", "are", "was", "were", "has", "have", "had",
    "does", "did", "can", "may", "must", "shall", "not", "into", "under", "about",
}


def build_reranker_passage(
    query: str,
    title: str,
    heading_hierarchy: str,
    content: str,
    *,
    act_alias: str = "",
    jurisdiction: str = "",
    section_number: str = "",
    article_number: str = "",
    head_chars: int = 380,
    tail_chars: int = 380,
) -> str:
    """
    Build a 2-window passage for cross-encoder reranking (P2):
      - Compact structured legal header (Act, Jurisdiction, Provision, Heading)
      - Window 1 (Head): opening definition / operative rule
      - Window 2 (Query-focused / Proviso): best-matching span in the remainder of the chunk
        (tie-broken toward Provided-that / Explanation / Exception clauses)
    """
    hdr_bits: list[str] = []
    if title:
        hdr_bits.append(title.strip()[:90])
    if act_alias:
        hdr_bits.append(f"[{act_alias}]")
    if jurisdiction:
        hdr_bits.append(f"({jurisdiction.strip()[:30]})")
    if section_number:
        hdr_bits.append(f"s.{section_number.strip()}")
    elif article_number:
        hdr_bits.append(f"Art.{article_number.strip()}")
    if heading_hierarchy:
        hdr_bits.append(heading_hierarchy.strip()[:90])
    header = " ".join(hdr_bits)

    text = re.sub(r"\s+", " ", (content or "")).strip()
    if len(text) <= head_chars + 80:
        return f"{header}\n{text}" if header else text

    win1 = text[:head_chars].rstrip()
    rest_start = max(head_chars - 40, 0)
    rest = text[rest_start:]

    q_toks = {t for t in _WORD_RE.findall((query or "").lower()) if t not in _STOP}
    best_pos = max(0, len(rest) - tail_chars)
    best_score = -1.0
    step = 120
    limit_pos = max(0, len(rest) - tail_chars)
    positions = list(range(0, limit_pos + 1, step))
    if limit_pos not in positions:
        positions.append(limit_pos)
    for pos in positions:
        seg = rest[pos : pos + tail_chars]
        seg_low = seg.lower()
        tok_hits = sum(1 for t in q_toks if t in seg_low) if q_toks else 0
        clause_bonus = 0.5 if _CLAUSE_HINT_RE.search(seg_low) else 0.0
        # Slight preference for later tail when scores tie (often holds operative proviso/contract-for-sale rule)
        tail_tie = 0.05 * (pos / max(limit_pos, 1))
        sc = tok_hits + clause_bonus + tail_tie
        if sc > best_score:
            best_score = sc
            best_pos = pos
    win2 = rest[best_pos : best_pos + tail_chars].strip()
    return f"{header}\n{win1} ... {win2}" if header else f"{win1} ... {win2}"


class OnnxCrossEncoderReranker:
    """
    Fast CPU cross-encoder reranker (e.g. Xenova/ms-marco-MiniLM-L-6-v2 INT8)
    that scores (query, chunk_text) pairs jointly with full cross-attention.
    ~22 MB on disk, ~120-200 ms for 20-28 pairs on CPU.
    """

    model_name = "onnx-ms-marco-MiniLM-L-6-v2-int8"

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
            raise FileNotFoundError(f"ONNX reranker files missing in {self.model_dir}")

        self.tokenizer = Tokenizer.from_file(str(tok_path))
        self.tokenizer.enable_truncation(max_length=max_length)
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

        so = ort.SessionOptions()
        so.intra_op_num_threads = max(1, intra_op_threads)
        so.inter_op_num_threads = 1
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(str(onnx_path), so, providers=["CPUExecutionProvider"])
        self._input_names = {i.name for i in self.session.get_inputs()}

    def score_pairs(self, query: str, passages: list[str]) -> list[float]:
        """Return raw cross-encoder relevance logits (higher = more relevant)."""
        if not passages:
            return []
        pairs = [(query, (p or "")[:1050]) for p in passages]
        encs = self.tokenizer.encode_batch(pairs)
        input_ids = np.array([e.ids for e in encs], dtype=np.int64)
        attn_mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
        feeds: dict[str, np.ndarray] = {
            "input_ids": input_ids,
            "attention_mask": attn_mask,
        }
        if "token_type_ids" in self._input_names:
            feeds["token_type_ids"] = np.array([e.type_ids for e in encs], dtype=np.int64)
        logits = self.session.run(None, feeds)[0].reshape(-1)
        return [float(x) for x in logits]

    @staticmethod
    def sigmoid_temp(logits: list[float], temperature: float = 2.5) -> list[float]:
        arr = np.asarray(logits, dtype=np.float32) / max(temperature, 1e-3)
        arr = np.clip(arr, -20.0, 20.0)
        return (1.0 / (1.0 + np.exp(-arr))).tolist()
