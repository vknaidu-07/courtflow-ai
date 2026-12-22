"""Stage 4: Hybrid Legal Retriever (Exact Provision + FTS5 BM25 + Dense Vector + RRF + Parent Expansion + Scoped Cache)."""

from __future__ import annotations

import hashlib
import re
import threading
import time
from collections import OrderedDict
from typing import Any

import numpy as np

from app.authorization.policies import CLASSIFICATION_RANK
from app.identity.models import Employee
from app.knowledge.act_aliases import COMPILED_ACT_RULES, detect_all_act_aliases
from app.knowledge.config import RAGSettings
from app.knowledge.embeddings import TfidfLsaEmbedder
from app.knowledge.models import QueryAnalysis, RetrievedEvidence
from app.knowledge.store import SQLiteKnowledgeStore

# Exact provision regex patterns (handles "Section 438 CrPC", "s. 138 NI Act", "Article 21", "BNS 103", "Rule 55")
EXACT_SEC_PAT = re.compile(
    r"\b(?:section|sec\.?|s\.|rule|article|art\.?)\s*(\d+[A-Z]?)\b", re.IGNORECASE
)
ACT_BEFORE_NUM_PAT = re.compile(
    r"\b(bns|bnss|bsa|ipc|crpc|iea|cpc|hma|hsa|ni\s*act|ibc|rti|pocso|dpdp|it\s*act)\s+(?:section\s+|sec\.?\s+|s\.\s*)?(\d+[A-Z]?)\b",
    re.IGNORECASE,
)


def analyze_query(query: str) -> QueryAnalysis:
    q = (query or "").strip()
    ql = q.lower()

    mentioned_acts = detect_all_act_aliases(q)
    exact_provisions: list[tuple[str, str]] = []
    seen_ep: set[tuple[str, str]] = set()

    # Pattern 1: "IPC 302", "BNS 103", "BNSS 531", "CrPC 438"
    for m in ACT_BEFORE_NUM_PAT.finditer(q):
        act_tokens = detect_all_act_aliases(m.group(1))
        alias = act_tokens[0] if act_tokens else ""
        num = m.group(2).upper()
        key = (alias, num)
        if key not in seen_ep:
            seen_ep.add(key)
            exact_provisions.append(key)

    # Pattern 2: "Section 138 of the NI Act" / "Article 21 of Constitution" / "Section 438 CrPC"
    for m in EXACT_SEC_PAT.finditer(q):
        num = m.group(1).upper()
        # Pick the Act alias CLOSEST in position to the section match (crucial for comparison queries!)
        win_start = max(0, m.start() - 30)
        win_end = min(len(q), m.end() + 55)
        window = q[win_start:win_end]
        best_alias = ""
        best_dist = 10_000
        for pat, a_name in COMPILED_ACT_RULES:
            for am in pat.finditer(window):
                abs_start = win_start + am.start()
                abs_end = win_start + am.end()
                if abs_start >= m.end():
                    dist = abs_start - m.end()  # immediately after section ("Section 438 CrPC")
                elif abs_end <= m.start():
                    dist = (m.start() - abs_end) + 8  # slight preference for trailing Act name
                else:
                    dist = 0
                if dist < best_dist:
                    best_dist = dist
                    best_alias = a_name
        alias = best_alias or (mentioned_acts[0] if mentioned_acts else "")
        if "art" in m.group(0).lower() and not best_alias:
            alias = "CONSTITUTION"
        key = (alias, num)
        if key not in seen_ep:
            seen_ep.add(key)
            exact_provisions.append(key)

    is_comparison = any(w in ql for w in ("difference between", "compare", "changed between", "vs ", "versus", "older and newer", "replaced by", "equivalent of", "corresponding"))
    is_temporal = any(w in ql for w in ("before july", "after july", "1 july 2024", "01-07-2024", "transition", "repeal", "savings", "531", "358", "old law", "new law", "applicable law", "ex post facto"))
    is_routing = any(w in ql for w in ("which section handles", "which department", "which branch", "which counter", "who handles", "where to file", "where should i submit", "which clerk", "routing", "section deals with"))
    is_procedure = any(w in ql for w in ("how to file", "documents required", "checklist", "procedure", "process", "steps", "format", "form ", "application"))
    is_ap = any(w in ql for w in ("andhra pradesh", "ap ", "aphc", "district court", "civil rules of practice", "criminal rules of practice", "pattadar", "ror", "esakshya", "court fee"))

    telugu = sum(1 for c in q if "\u0c00" <= c <= "\u0c7f")
    deva = sum(1 for c in q if "\u0900" <= c <= "\u097f")
    lang = "te" if telugu > 2 else ("hi" if deva > 2 else "en")

    target_jur = []
    if is_ap:
        target_jur.append("Andhra Pradesh")
    return QueryAnalysis(
        original_query=q,
        normalized_query=re.sub(r"\s+", " ", ql),
        exact_provisions=exact_provisions,
        mentioned_acts=mentioned_acts,
        is_comparison=is_comparison,
        is_temporal=is_temporal,
        is_routing=is_routing,
        is_procedure=is_procedure,
        is_ap_specific=is_ap,
        detected_language=lang,
        target_jurisdictions=target_jur,
    )


class HybridRetriever:
    """
    Hybrid legal retriever with permission filtering, exact provision matching,
    FTS5 BM25, dense semantic vector cosine similarity, RRF fusion, lightweight
    domain reranking, parent-chunk context expansion, and authorization-scoped TTL cache.
    """

    def __init__(self, store: SQLiteKnowledgeStore, settings: RAGSettings) -> None:
        self.store = store
        self.settings = settings
        self._embedder: TfidfLsaEmbedder | None = None
        self._vec_chunk_ids: list[str] = []
        self._vec_matrix: np.ndarray | None = None
        self._vec_id_to_row: dict[str, int] = {}
        self._cache: OrderedDict[str, tuple[float, list[RetrievedEvidence], dict[str, Any]]] = OrderedDict()
        self._lock = threading.RLock()
        self.reload_embeddings()

    def reload_embeddings(self) -> bool:
        if self.settings.vectorizer_path.exists() and self.settings.embeddings_path.exists():
            try:
                emb, cids, mat = TfidfLsaEmbedder.load(self.settings.vectorizer_path, self.settings.embeddings_path)
                with self._lock:
                    self._embedder = emb
                    self._vec_chunk_ids = cids
                    self._vec_matrix = mat
                    self._vec_id_to_row = {cid: i for i, cid in enumerate(cids)}
                    self._cache.clear()
                return True
            except Exception:
                return False
        return False

    def _auth_scope_key(self, employee: Employee, query: str, include_unapproved: bool) -> str:
        sections = ",".join(sorted(employee.permitted_sections()))
        roles = ",".join(sorted(employee.roles))
        raw = "|".join([
            self.store.get_corpus_version(),
            employee.court_unit,
            roles,
            employee.classification_ceiling,
            sections,
            "1" if include_unapproved else "0",
            query.strip().lower(),
        ])
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]

    def _vector_search(self, query: str, top_k: int) -> list[tuple[str, float]]:
        with self._lock:
            if self._embedder is None or self._vec_matrix is None or len(self._vec_chunk_ids) == 0:
                return []
            q_vec = self._embedder.transform_one(query)
            # Cosine similarity (vectors are L2-normalized)
            sims = self._vec_matrix @ q_vec
            k = min(top_k, len(sims))
            if k <= 0:
                return []
            idx = np.argpartition(sims, -k)[-k:]
            idx = idx[np.argsort(sims[idx])[::-1]]
            return [(self._vec_chunk_ids[int(i)], float(sims[int(i)])) for i in idx if sims[int(i)] > 0.05]

    def retrieve(
        self,
        query: str,
        employee: Employee,
        *,
        top_k: int | None = None,
        include_unapproved: bool = False,
        conversation_context: str = "",
    ) -> tuple[list[RetrievedEvidence], dict[str, Any]]:
        t0 = time.perf_counter()
        final_k = top_k or self.settings.final_evidence_count
        effective_query = query.strip()
        if not effective_query:
            return [], {"latency_ms": 0.0, "cache_hit": False, "analysis": {}}

        cache_key = self._auth_scope_key(employee, effective_query + " " + conversation_context[:160], include_unapproved)
        with self._lock:
            hit = self._cache.get(cache_key)
            if hit and (time.time() - hit[0]) < self.settings.cache_ttl_seconds:
                self._cache.move_to_end(cache_key)
                meta = dict(hit[2])
                meta["cache_hit"] = True
                meta["latency_ms"] = round((time.perf_counter() - t0) * 1000, 2)
                return hit[1], meta

        analysis = analyze_query(effective_query)
        max_rank = CLASSIFICATION_RANK.get(employee.classification_ceiling, 0)
        permitted_sections = employee.permitted_sections()
        is_admin = "system_administrator" in employee.roles or "chief_administrative_officer" in employee.roles

        # For follow-up questions with pronouns/short text, augment search with concise prior context
        search_text = effective_query
        if conversation_context and len(effective_query.split()) <= 10:
            search_text = f"{effective_query} {conversation_context[:200]}"

        # 1. Exact provision lookup (highest precision)
        exact_ids: list[str] = []
        t_exact0 = time.perf_counter()
        for act_alias, num in analysis.exact_provisions:
            ids = self.store.exact_provision_lookup(
                act_alias, num, limit=6, max_rank=max_rank,
                court_unit="", include_unapproved=include_unapproved and is_admin,
            )
            exact_ids.extend(ids)
        t_exact_ms = (time.perf_counter() - t_exact0) * 1000

        # 2. Keyword FTS5 BM25 search
        t_fts0 = time.perf_counter()
        fts_hits = self.store.fts_search(
            search_text,
            limit=self.settings.fts_candidates,
            max_rank=max_rank,
            court_unit="",
            include_unapproved=include_unapproved and is_admin,
        )
        t_fts_ms = (time.perf_counter() - t_fts0) * 1000

        # 3. Dense semantic vector search
        t_vec0 = time.perf_counter()
        vec_hits = self._vector_search(search_text, self.settings.vector_candidates)
        t_vec_ms = (time.perf_counter() - t_vec0) * 1000

        # 4. Reciprocal Rank Fusion (RRF)
        rrf_k = self.settings.rrf_k
        scores: dict[str, float] = {}
        sources: dict[str, set[str]] = {}

        for rank, cid in enumerate(dict.fromkeys(exact_ids), start=1):
            scores[cid] = scores.get(cid, 0.0) + (3.2 / (10 + rank))
            sources.setdefault(cid, set()).add("exact_provision")

        for rank, (cid, _) in enumerate(fts_hits, start=1):
            scores[cid] = scores.get(cid, 0.0) + (1.0 / (rrf_k + rank))
            sources.setdefault(cid, set()).add("fts5_bm25")

        for rank, (cid, _) in enumerate(vec_hits, start=1):
            scores[cid] = scores.get(cid, 0.0) + (0.95 / (rrf_k + rank))
            sources.setdefault(cid, set()).add("dense_vector")

        candidate_ids = sorted(scores.keys(), key=lambda c: scores[c], reverse=True)[: max(final_k * 5, 30)]
        rows = self.store.get_chunks_with_docs(candidate_ids)

        # 5. Strict authorization check + domain-aware lightweight reranking
        t_rerank0 = time.perf_counter()
        reranked: list[tuple[float, dict[str, Any]]] = []
        q_tokens = set(re.findall(r"[a-z0-9]{3,}", analysis.normalized_query))

        for cid in candidate_ids:
            row = rows.get(cid)
            if not row:
                continue
            # Enforce authorization invariants (defense-in-depth)
            doc_rank = CLASSIFICATION_RANK.get(row.get("access_classification", "CONFIDENTIAL"), 99)
            if doc_rank > max_rank:
                continue
            if row.get("court_unit", "*") != "*" and row["court_unit"] != employee.court_unit:
                continue
            if row.get("section_scope", "*") != "*" and row["section_scope"] not in permitted_sections:
                continue
            if row.get("doc_is_duplicate"):
                continue
            if not (include_unapproved and is_admin) and row.get("doc_approval") != "approved":
                continue

            s = scores[cid]
            # Language match boost (prevents Telugu/Hindi edition from outranking English on English query)
            doc_title_low = (row.get("doc_title") or "").lower()
            doc_lang = (row.get("doc_language") or "en").lower()
            q_low = analysis.normalized_query
            wants_te = "telugu" in q_low or analysis.detected_language == "te"
            wants_hi = "hindi" in q_low or analysis.detected_language == "hi"
            if not wants_te and ("telugu" in doc_title_low or doc_lang == "te"):
                s *= 0.45
            elif not wants_hi and ("hindi" in doc_title_low or doc_lang == "hi"):
                s *= 0.55
            elif wants_te and ("telugu" in doc_title_low or doc_lang == "te"):
                s *= 1.45
            elif wants_hi and ("hindi" in doc_title_low or doc_lang == "hi"):
                s *= 1.45

            # Temporal criminal-law boost (after vs before 1 July 2024)
            act_al = row.get("act_alias") or ""
            if any(p in q_low for p in ("after 1 july 2024", "after july 2024", "new criminal", "new law")):
                if act_al in ("BNS_2023", "BNSS_2023", "BSA_2023"):
                    s *= 1.65
                elif act_al in ("IPC_1860", "CRPC_1973", "IEA_1872"):
                    s *= 0.72
            elif any(p in q_low for p in ("before 1 july 2024", "before july 2024", "old law", "older")):
                if act_al in ("IPC_1860", "CRPC_1973", "IEA_1872"):
                    s *= 1.35

            # Boost matching Act alias mentioned in query
            if analysis.mentioned_acts and act_al in analysis.mentioned_acts:
                s *= 1.45
            # Slight demotion for cross-act confusion when query explicitly specifies an Act
            elif analysis.mentioned_acts and act_al and act_al not in analysis.mentioned_acts:
                if not analysis.is_comparison and not analysis.is_temporal:
                    s *= 0.80
            # Boost Andhra Pradesh documents when query asks about AP / District Judiciary rules
            if analysis.is_ap_specific and "andhra pradesh" in (row.get("jurisdiction", "") + " " + row.get("doc_title", "")).lower():
                s *= 1.30
            # Boost exact heading term overlap
            hd_low = (row.get("heading_hierarchy") or "").lower()
            hd_overlap = sum(1 for tok in q_tokens if tok in hd_low)
            if hd_overlap:
                s += 0.015 * min(hd_overlap, 4)
            # Slight boost for clean full-text documents vs partial
            if row.get("doc_quality") == "good":
                s *= 1.05
            reranked.append((s, row))

        reranked.sort(key=lambda pair: pair[0], reverse=True)

        # Diversify: cap chunks per single document (unless exact comparison/lookup demands more)
        max_per_doc = 3 if (analysis.exact_provisions or analysis.is_comparison) else 2
        per_doc: dict[str, int] = {}
        selected: list[tuple[float, dict[str, Any]]] = []
        for s, row in reranked:
            did = str(row["doc_id"])
            if per_doc.get(did, 0) >= max_per_doc:
                continue
            per_doc[did] = per_doc.get(did, 0) + 1
            selected.append((s, row))
            if len(selected) >= final_k:
                break

        # 6. Parent-child context expansion for subsections/provisos
        parent_ids = [str(r["parent_chunk_id"]) for _, r in selected if r.get("parent_chunk_id")]
        parent_map = self.store.get_chunks_with_docs(parent_ids) if parent_ids else {}

        evidence: list[RetrievedEvidence] = []
        for i, (s, row) in enumerate(selected, start=1):
            pid = row.get("parent_chunk_id")
            parent_ctx = ""
            if pid and pid in parent_map:
                parent_ctx = (parent_map[pid].get("content") or "")[:900]
            cid = str(row["chunk_id"])
            evidence.append(
                RetrievedEvidence(
                    citation_id=f"C{i}",
                    chunk_id=cid,
                    doc_id=str(row["doc_id"]),
                    doc_title=str(row["doc_title"]),
                    doc_category=str(row["doc_category"]),
                    doc_type=str(row["doc_type"]),
                    act_alias=str(row.get("act_alias") or ""),
                    section_number=str(row.get("section_number") or ""),
                    article_number=str(row.get("article_number") or ""),
                    heading_hierarchy=str(row.get("heading_hierarchy") or ""),
                    page_start=row.get("page_start"),
                    page_end=row.get("page_end"),
                    jurisdiction=str(row.get("jurisdiction") or ""),
                    effective_date=str(row.get("effective_date") or ""),
                    current_status=str(row.get("current_status") or ""),
                    extraction_quality=str(row.get("doc_quality") or ""),
                    content=str(row.get("content") or ""),
                    parent_context=parent_ctx,
                    score=s,
                    match_sources=sorted(sources.get(cid, set())),
                )
            )

        t_rerank_ms = (time.perf_counter() - t_rerank0) * 1000
        total_ms = (time.perf_counter() - t0) * 1000
        meta = {
            "cache_hit": False,
            "latency_ms": round(total_ms, 2),
            "exact_ms": round(t_exact_ms, 2),
            "fts_ms": round(t_fts_ms, 2),
            "vector_ms": round(t_vec_ms, 2),
            "rerank_ms": round(t_rerank_ms, 2),
            "exact_candidates": len(exact_ids),
            "fts_candidates": len(fts_hits),
            "vector_candidates": len(vec_hits),
            "final_count": len(evidence),
            "top_score": round(evidence[0].score, 5) if evidence else 0.0,
            "analysis": {
                "exact_provisions": analysis.exact_provisions,
                "mentioned_acts": analysis.mentioned_acts,
                "is_comparison": analysis.is_comparison,
                "is_temporal": analysis.is_temporal,
                "is_routing": analysis.is_routing,
                "is_procedure": analysis.is_procedure,
                "is_ap_specific": analysis.is_ap_specific,
                "language": analysis.detected_language,
            },
        }
        with self._lock:
            self._cache[cache_key] = (time.time(), evidence, meta)
            while len(self._cache) > self.settings.cache_max_entries:
                self._cache.popitem(last=False)
        return evidence, meta
