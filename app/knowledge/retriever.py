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
from app.knowledge.act_aliases import (
    ACT_CANONICAL_YEARS,
    COMPILED_ACT_RULES,
    COMPILED_CONCEPT_CROSSWALK,
    detect_all_act_aliases,
    extract_named_act_mentions,
    match_crossref_clusters,
)
from app.knowledge.config import RAGSettings
from app.knowledge.embeddings import OnnxBgeEmbedder, TfidfLsaEmbedder
from app.knowledge.reranker import OnnxCrossEncoderReranker, build_reranker_passage
from app.knowledge.state_amendments import (
    DOC_SCOPE_RULES,
    detect_query_scopes,
    is_other_state_amendment_chunk,
)
from app.knowledge.models import QueryAnalysis, RetrievedEvidence
from app.knowledge.store import SQLiteKnowledgeStore

# Exact provision regex patterns (handles "Section 438 CrPC", "s. 138 NI Act", "Article 21", "BNS 103", "Rule 55", "Order VII Rule 11")
EXACT_SEC_PAT = re.compile(
    r"\b(?:section|sec\.?|s\.|rule|article|art\.?)\s*(\d+[A-Z]?)\b", re.IGNORECASE
)
ACT_BEFORE_NUM_PAT = re.compile(
    r"\b(bns|bnss|bsa|ipc|crpc|iea|cpc|hma|hsa|ni\s*act|ibc|rti|pocso|dpdp|it\s*act)\s+(?:section\s+|sec\.?\s+|s\.\s*)?(\d+[A-Z]?)\b",
    re.IGNORECASE,
)
ORDER_RULE_PAT = re.compile(
    r"\border\s*([ivxlcdm]+|\d+)\s*,?\s*rule\s*(\d+[a-z]?)\b", re.IGNORECASE
)
TOC_LINE_RE = re.compile(r"\.{4,}\s*\d+|arrangement of sections|table of contents", re.IGNORECASE)
SCHEDULE_BODY_RE = re.compile(
    r"\b(autonomous districts|amendment of the schedule|piracies and crimes|commercial and industrial monopolies|sixth schedule|seventh schedule|fifth schedule|union list|concurrent list|state list)\b",
    re.IGNORECASE,
)
_ROMAN_MAP = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def _roman_to_int(val: str) -> int | None:
    s = val.strip().upper()
    if s.isdigit():
        return int(s)
    total = 0
    prev = 0
    for ch in reversed(s):
        v = _ROMAN_MAP.get(ch)
        if v is None:
            return None
        total = total - v if v < prev else total + v
        prev = v
    return total if total > 0 else None


def _int_to_roman(n: int) -> str:
    pairs = [(50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    out: list[str] = []
    for val, sym in pairs:
        while n >= val:
            out.append(sym)
            n -= val
    return "".join(out)


def _check_unknown_named_act(query: str) -> tuple[bool, set[str]]:
    """
    Detect capitalized '<Name> Act <Year>' mentions whose year clearly mismatches
    the canonical Indian statute matched by substring (e.g. 'Martian Space Arbitration Act 2099').
    Returns (has_mismatched_act, aliases_to_suppress).
    """
    mismatched = False
    suppressed: set[str] = set()
    for phrase, year in extract_named_act_mentions(query):
        matched = detect_all_act_aliases(phrase)
        if year and matched:
            yr_int = int(year)
            for alias in matched:
                canonical_years = ACT_CANONICAL_YEARS.get(alias)
                if canonical_years and year not in canonical_years:
                    # Reject clearly wrong/fictional enactment years (e.g. 2099 vs 1996)
                    # Allow small tolerance (e.g., amendment reprint years off by <=2 when <= current year)
                    if yr_int > 2027 or all(abs(yr_int - int(cy)) > 2 for cy in canonical_years):
                        suppressed.add(alias)
                        mismatched = True
        elif year and not matched and int(year) > 2027:
            mismatched = True
    return mismatched, suppressed


def _expand_concepts(query: str, mentioned_acts: list[str], is_old_law: bool, is_new_law: bool) -> tuple[list[tuple[str, str]], list[str], list[str]]:
    """Map everyday legal phrases to canonical (act_alias, section_number) & FTS expansion terms."""
    extra_provs: list[tuple[str, str]] = []
    extra_acts: list[str] = []
    extra_terms: list[str] = []
    for pat, new_p, old_p, terms in COMPILED_CONCEPT_CROSSWALK:
        if not pat.search(query):
            continue
        chosen = old_p if (is_old_law and not is_new_law) else new_p
        for act_a, num in chosen:
            if (act_a, num) not in extra_provs:
                extra_provs.append((act_a, num))
            if act_a not in mentioned_acts and act_a not in extra_acts:
                extra_acts.append(act_a)
        extra_terms.extend(terms)
    return extra_provs, extra_acts, extra_terms


def analyze_query(query: str) -> QueryAnalysis:
    q = (query or "").strip()
    ql = q.lower()

    has_mismatched_act, suppressed_aliases = _check_unknown_named_act(q)
    mentioned_acts = [a for a in detect_all_act_aliases(q) if a not in suppressed_aliases]
    exact_provisions: list[tuple[str, str]] = []
    seen_ep: set[tuple[str, str]] = set()

    # Pattern 0: "Order VII Rule 11" / "Order 7 Rule 11" (CPC default when no other Act specified)
    for m in ORDER_RULE_PAT.finditer(q):
        rule_num = m.group(2).upper()
        alias = mentioned_acts[0] if mentioned_acts else "CPC_1908"
        if alias not in mentioned_acts:
            mentioned_acts.append(alias)
        key = (alias, rule_num)
        if key not in seen_ep:
            seen_ep.add(key)
            exact_provisions.append(key)

    # Pattern 1: "IPC 302", "BNS 103", "BNSS 531", "CrPC 438"
    for m in ACT_BEFORE_NUM_PAT.finditer(q):
        act_tokens = [a for a in detect_all_act_aliases(m.group(1)) if a not in suppressed_aliases]
        alias = act_tokens[0] if act_tokens else ""
        num = m.group(2).upper()
        if alias:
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
            if a_name in suppressed_aliases:
                continue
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
        if has_mismatched_act and not alias:
            continue
        key = (alias, num)
        if key not in seen_ep:
            seen_ep.add(key)
            exact_provisions.append(key)

    is_comparison = any(w in ql for w in ("difference between", "compare", "changed between", "vs ", "versus", "older and newer", "replaced by", "equivalent of", "corresponding"))
    is_temporal = any(w in ql for w in ("before july", "after july", "before 1 july", "after 1 july", "1 july 2024", "01-07-2024", "transition", "repeal", "savings", "531", "358", "old law", "new law", "applicable law", "ex post facto"))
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
        self._embedder: OnnxBgeEmbedder | TfidfLsaEmbedder | None = None
        self._embedding_backend: str = "none"
        self._reranker: OnnxCrossEncoderReranker | None = None
        self._reranker_backend: str = "none"
        self._vec_chunk_ids: list[str] = []
        self._vec_matrix: np.ndarray | None = None
        self._vec_id_to_row: dict[str, int] = {}
        self._cache: OrderedDict[str, tuple[float, list[RetrievedEvidence], dict[str, Any]]] = OrderedDict()
        self._lock = threading.RLock()
        self.reload_embeddings()
        self.reload_reranker()

    def reload_reranker(self) -> bool:
        mode = (self.settings.reranker_enabled or "auto").lower()
        if mode in ("false", "0", "no", "off"):
            with self._lock:
                self._reranker = None
                self._reranker_backend = "disabled"
            return False
        if self.settings.reranker_model_dir.exists():
            try:
                rr = OnnxCrossEncoderReranker(self.settings.reranker_model_dir)
                with self._lock:
                    self._reranker = rr
                    self._reranker_backend = rr.model_name
                    self._cache.clear()
                return True
            except Exception:
                with self._lock:
                    self._reranker = None
                    self._reranker_backend = "none"
                return False
        return False

    def reload_embeddings(self) -> bool:
        backend = (self.settings.embedding_backend or "auto").lower()
        # 1. Prefer local INT8 ONNX BGE-small neural dense index when built
        if backend in ("auto", "onnx_bge"):
            if (
                self.settings.onnx_model_dir.exists()
                and self.settings.onnx_embeddings_path.exists()
                and self.settings.onnx_chunk_ids_path.exists()
            ):
                try:
                    emb, cids, mat = OnnxBgeEmbedder.load(
                        self.settings.onnx_model_dir,
                        self.settings.onnx_embeddings_path,
                        self.settings.onnx_chunk_ids_path,
                        mmap=self.settings.mmap_embeddings,
                    )
                    with self._lock:
                        self._embedder = emb
                        self._embedding_backend = emb.model_name
                        self._vec_chunk_ids = cids
                        self._vec_matrix = mat
                        self._vec_id_to_row = {cid: i for i, cid in enumerate(cids)}
                        self._cache.clear()
                    return True
                except Exception:
                    if backend == "onnx_bge":
                        return False
        # 2. Fallback to legacy local TF-IDF + LSA index
        if backend in ("auto", "tfidf_lsa"):
            if self.settings.vectorizer_path.exists() and self.settings.embeddings_path.exists():
                try:
                    emb, cids, mat = TfidfLsaEmbedder.load(self.settings.vectorizer_path, self.settings.embeddings_path)
                    with self._lock:
                        self._embedder = emb
                        self._embedding_backend = emb.model_name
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
            # Cosine similarity (vectors are L2-normalized); chunk float16 mmap slices to stay low-RAM
            if self._vec_matrix.dtype == np.float16:
                n_rows = self._vec_matrix.shape[0]
                sims = np.empty(n_rows, dtype=np.float32)
                bs = 16384
                for start in range(0, n_rows, bs):
                    end = min(start + bs, n_rows)
                    sims[start:end] = self._vec_matrix[start:end].astype(np.float32) @ q_vec
            else:
                sims = self._vec_matrix @ q_vec
            k = min(top_k, len(sims))
            if k <= 0:
                return []
            min_sim = 0.35 if isinstance(self._embedder, OnnxBgeEmbedder) else 0.05
            idx = np.argpartition(sims, -k)[-k:]
            idx = idx[np.argsort(sims[idx])[::-1]]
            return [(self._vec_chunk_ids[int(i)], float(sims[int(i)])) for i in idx if sims[int(i)] > min_sim]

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
        has_mismatched_act, suppressed_aliases = _check_unknown_named_act(effective_query)
        # Strict abstention for fictional / year-mismatched statutes (e.g. "Martian Space Arbitration Act 2099")
        if has_mismatched_act and not analysis.mentioned_acts:
            meta = {
                "cache_hit": False,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                "exact_ms": 0.0,
                "fts_ms": 0.0,
                "vector_ms": 0.0,
                "rerank_ms": 0.0,
                "exact_candidates": 0,
                "fts_candidates": 0,
                "vector_candidates": 0,
                "final_count": 0,
                "top_score": 0.0,
                "abstained_reason": "unknown_or_mismatched_act",
                "suppressed_aliases": sorted(suppressed_aliases),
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
            return [], meta

        max_rank = CLASSIFICATION_RANK.get(employee.classification_ceiling, 0)
        permitted_sections = employee.permitted_sections()
        is_admin = "system_administrator" in employee.roles or "chief_administrative_officer" in employee.roles

        q_low_init = analysis.normalized_query
        is_new_law = any(p in q_low_init for p in ("after 1 july 2024", "after july 2024", "new criminal", "new law", "bns", "bnss", "bsa"))
        is_old_law = any(p in q_low_init for p in ("before 1 july 2024", "before july 2024", "old law", "older", "ipc", "crpc", "indian evidence act", "iea"))
        concept_provs, concept_acts, concept_terms = _expand_concepts(effective_query, analysis.mentioned_acts, is_old_law, is_new_law)
        effective_acts = list(dict.fromkeys([*analysis.mentioned_acts, *concept_acts]))
        effective_provs = list(dict.fromkeys([*analysis.exact_provisions, *concept_provs]))
        concept_prov_set = set(concept_provs)

        # For follow-up questions with pronouns/short text, augment search with concise prior context
        search_text = effective_query
        if conversation_context and len(effective_query.split()) <= 10:
            search_text = f"{effective_query} {conversation_context[:200]}"
        expanded_fts_text = f"{search_text} {' '.join(concept_terms)}" if concept_terms else search_text

        # 1. Exact provision lookup (highest precision; pulls up to 20 so operative body beats Schedule/TOC)
        order_match_pre = ORDER_RULE_PAT.search(effective_query)
        order_hint_sql = ""
        if order_match_pre:
            o_num_pre = _roman_to_int(order_match_pre.group(1))
            if o_num_pre:
                order_hint_sql = f"ORDER {_int_to_roman(o_num_pre)}"
        if not order_hint_sql:
            for ct in concept_terms:
                if ct.upper().startswith("ORDER "):
                    order_hint_sql = ct.upper()
                    break

        exact_ids: list[str] = []
        concept_exact_ids: set[str] = set()
        crossref_ids: list[str] = []
        missing_exact_provisions: list[str] = []
        explicit_prov_set = set(analysis.exact_provisions)
        crossref_provs, pillar_acts = match_crossref_clusters(effective_query)

        t_exact0 = time.perf_counter()
        for act_alias, num in effective_provs:
            h_hint = order_hint_sql if act_alias == "CPC_1908" else ""
            ids = self.store.exact_provision_lookup(
                act_alias, num, limit=20, max_rank=max_rank,
                court_unit="", include_unapproved=include_unapproved and is_admin,
                preferred_language=analysis.detected_language,
                heading_hint=h_hint,
            )
            if not ids and (act_alias, num) in explicit_prov_set:
                missing_exact_provisions.append(f"{act_alias or 'ANY'}:{num}")
            exact_ids.extend(ids)
            if (act_alias, num) in concept_prov_set:
                concept_exact_ids.update(ids)

        # Complementary statutory cross-reference clusters (P2)
        seen_exact_set = set(exact_ids)
        for act_alias, num in crossref_provs:
            if (act_alias, num) in explicit_prov_set or (act_alias, num) in concept_prov_set:
                continue
            ids = self.store.exact_provision_lookup(
                act_alias, num, limit=4, max_rank=max_rank,
                court_unit="", include_unapproved=include_unapproved and is_admin,
                preferred_language=analysis.detected_language,
            )
            for cid in ids:
                if cid not in seen_exact_set:
                    crossref_ids.append(cid)
                    seen_exact_set.add(cid)
            if act_alias and act_alias not in effective_acts:
                effective_acts.append(act_alias)
        t_exact_ms = (time.perf_counter() - t_exact0) * 1000

        # 2. Keyword FTS5 BM25 search (global + Act-scoped when user names an Act/concept!)
        t_fts0 = time.perf_counter()
        fts_hits = self.store.fts_search(
            expanded_fts_text,
            limit=self.settings.fts_candidates,
            max_rank=max_rank,
            court_unit="",
            include_unapproved=include_unapproved and is_admin,
        )
        scoped_fts_hits: list[tuple[str, float]] = []
        if effective_acts:
            scoped_fts_hits = self.store.fts_search(
                expanded_fts_text,
                limit=self.settings.fts_candidates,
                max_rank=max_rank,
                court_unit="",
                include_unapproved=include_unapproved and is_admin,
                act_aliases=effective_acts,
            )
        t_fts_ms = (time.perf_counter() - t_fts0) * 1000

        # 3. Dense semantic vector search
        t_vec0 = time.perf_counter()
        vec_hits = self._vector_search(expanded_fts_text, self.settings.vector_candidates)
        t_vec_ms = (time.perf_counter() - t_vec0) * 1000

        # 4. Reciprocal Rank Fusion (RRF) — give neural dense vectors higher weight on paraphrased queries
        rrf_k = self.settings.rrf_k
        is_neural = isinstance(self._embedder, OnnxBgeEmbedder)
        has_exact_intent = bool(analysis.exact_provisions)
        w_fts = 1.0 if has_exact_intent else (0.85 if is_neural else 1.0)
        w_vec = (1.15 if has_exact_intent else 1.45) if is_neural else 0.95
        scores: dict[str, float] = {}
        sources: dict[str, set[str]] = {}

        for rank, cid in enumerate(dict.fromkeys(exact_ids), start=1):
            weight = 2.8 if cid in concept_exact_ids else 3.2
            scores[cid] = scores.get(cid, 0.0) + (weight / (10 + rank))
            sources.setdefault(cid, set()).add("exact_provision")

        for rank, cid in enumerate(dict.fromkeys(crossref_ids), start=1):
            scores[cid] = scores.get(cid, 0.0) + (1.65 / (12 + rank))
            sources.setdefault(cid, set()).add("crossref_cluster")

        for rank, (cid, _) in enumerate(fts_hits, start=1):
            scores[cid] = scores.get(cid, 0.0) + (w_fts / (rrf_k + rank))
            sources.setdefault(cid, set()).add("fts5_bm25")

        for rank, (cid, _) in enumerate(scoped_fts_hits, start=1):
            scores[cid] = scores.get(cid, 0.0) + (1.25 / (rrf_k + rank))
            sources.setdefault(cid, set()).add("fts5_act_scoped")

        for rank, (cid, _) in enumerate(vec_hits, start=1):
            scores[cid] = scores.get(cid, 0.0) + (w_vec / (rrf_k + rank))
            sources.setdefault(cid, set()).add("dense_vector")

        candidate_ids = sorted(scores.keys(), key=lambda c: scores[c], reverse=True)[: max(final_k * 10, 60)]
        rows = self.store.get_chunks_with_docs(candidate_ids)

        # 5. Strict authorization check + domain-aware applicability multipliers (P2)
        t_rerank0 = time.perf_counter()
        reranked: list[tuple[float, dict[str, Any]]] = []
        app_mult_by_cid: dict[str, float] = {}
        q_stop = {"the", "and", "for", "that", "this", "with", "from", "what", "which", "who", "when", "where", "how", "why", "section", "article", "rule", "act", "code", "india", "indian", "andhra", "pradesh"}
        q_tokens = {tok for tok in re.findall(r"[a-z0-9]{3,}", analysis.normalized_query) if tok not in q_stop}
        order_match = ORDER_RULE_PAT.search(effective_query)
        wanted_order_roman = ""
        if order_match:
            o_num = _roman_to_int(order_match.group(1))
            if o_num:
                wanted_order_roman = f"ORDER {_int_to_roman(o_num)}".lower()
        wants_schedule = any(w in q_low_init for w in ("schedule", "union list", "state list", "concurrent list", "sixth schedule", "seventh schedule", "autonomous district"))
        wants_te = "telugu" in q_low_init or analysis.detected_language == "te"
        wants_hi = "hindi" in q_low_init or analysis.detected_language == "hi"
        concept_term_lows = [t.lower() for t in concept_terms]
        q_scopes = detect_query_scopes(effective_query)
        wants_other_state = any(
            st in q_low_init for st in ("karnataka", "maharashtra", "tamil nadu", "uttar pradesh", "kerala", "gujarat", "rajasthan", "west bengal", "madhya pradesh")
        )
        ap_targeted = analysis.is_ap_specific or ("Andhra Pradesh" in analysis.target_jurisdictions)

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

            # Explicit applicability multiplier preserved through Stage 5b cross-encoder reranking (P2)
            app_mult = 1.0
            base_s = scores[cid]
            # Language match boost (prevents Telugu/Hindi edition from outranking English on English query)
            doc_title_low = (row.get("doc_title") or "").lower()
            doc_lang = (row.get("doc_language") or "en").lower()
            if not wants_te and ("telugu" in doc_title_low or doc_lang == "te"):
                app_mult *= 0.35
            elif not wants_hi and ("hindi" in doc_title_low or doc_lang == "hi"):
                app_mult *= 0.45
            elif wants_te and ("telugu" in doc_title_low or doc_lang == "te"):
                app_mult *= 1.35
            elif wants_hi and ("hindi" in doc_title_low or doc_lang == "hi"):
                app_mult *= 1.35

            content_low = (row.get("content") or "").lower()
            hd_low = (row.get("heading_hierarchy") or "").lower()

            # Demote TOC / Arrangement of Sections chunks vs operative provisions
            if TOC_LINE_RE.search(content_low[:500]) or (len(content_low.strip()) < 140 and "crossref_cluster" in sources.get(cid, set())):
                app_mult *= 0.50

            # Demote Schedule/List entries (e.g. 6th Schedule para 21 vs Article 21!) unless query asks for a Schedule
            if not wants_schedule and SCHEDULE_BODY_RE.search(content_low[:350]):
                app_mult *= 0.45

            # Boost exact Order heading match ("ORDER VII")
            if wanted_order_roman and wanted_order_roman in hd_low:
                app_mult *= 1.45

            # Boost query-term & concept-term overlap inside actual chunk heading + body
            s_boost = 1.0
            hd_add = 0.0
            if q_tokens:
                body_sample = content_low[:1200]
                body_hits = sum(1 for tok in q_tokens if tok in body_sample)
                hd_overlap = sum(1 for tok in q_tokens if tok in hd_low)
                overlap_ratio = body_hits / max(len(q_tokens), 1)
                s_boost *= (1.0 + 0.55 * overlap_ratio)
                if hd_overlap:
                    hd_add = 0.02 * min(hd_overlap, 4)

            if concept_term_lows:
                ct_hits = sum(1 for ct in concept_term_lows if ct in content_low[:1200] or ct in hd_low)
                if ct_hits:
                    s_boost *= (1.0 + 0.25 * min(ct_hits, 3))

            # Temporal criminal-law boost (after vs before 1 July 2024)
            act_al = row.get("act_alias") or ""
            if is_new_law and not is_old_law:
                if act_al in ("BNS_2023", "BNSS_2023", "BSA_2023"):
                    app_mult *= 1.45
                elif act_al in ("IPC_1860", "CRPC_1973", "IEA_1872"):
                    app_mult *= 0.65
            elif is_old_law and not is_new_law:
                if act_al in ("IPC_1860", "CRPC_1973", "IEA_1872"):
                    app_mult *= 1.30

            # Boost matching Act alias mentioned in query (or concept-mapped)
            if effective_acts and act_al in effective_acts:
                app_mult *= 1.35 if act_al in analysis.mentioned_acts else 1.22
            # Slight demotion for cross-act confusion when query explicitly specifies an Act
            elif analysis.mentioned_acts and act_al and act_al not in analysis.mentioned_acts:
                if not analysis.is_comparison and not analysis.is_temporal:
                    app_mult *= 0.78
            # Scope & Jurisdiction enforcement (P1): prevent cross-domain & foreign-state contamination
            did_str = str(row.get("doc_id") or "")
            act_al_chk = str(row.get("act_alias") or "")
            doc_scopes = DOC_SCOPE_RULES.get(did_str, set()) | DOC_SCOPE_RULES.get(act_al_chk, set())
            # 1) Never surface AP Apartments Act on raw agricultural-land queries unless user mentions apartments/flats
            if "apartments_urban" in doc_scopes and q_scopes["mentions_agricultural"] and not q_scopes["mentions_apartments"]:
                continue
            elif "apartments_urban" in doc_scopes and not q_scopes["mentions_apartments"]:
                app_mult *= 0.45
            # 2) Demote Supreme Court Rules on District/Trial Court queries unless Supreme Court is asked
            if "court_supreme" in doc_scopes and not q_scopes["mentions_supreme_court"]:
                app_mult *= 0.35 if q_scopes["mentions_district_court"] else 0.70
            # 3) Demote embedded other-state amendments (e.g. Karnataka inside Central Registration Act) unless requested
            if not wants_other_state and is_other_state_amendment_chunk(row.get("content") or "", row.get("doc_title") or ""):
                app_mult *= 0.30 if ap_targeted else 0.65

            # Boost Andhra Pradesh documents when query asks about AP / District Judiciary rules
            if ap_targeted and "andhra pradesh" in (row.get("jurisdiction", "") + " " + row.get("doc_title", "")).lower():
                app_mult *= 1.28
            # Slight boost for clean full-text documents vs partial
            if row.get("doc_quality") == "good":
                app_mult *= 1.05

            s = (base_s * s_boost + hd_add) * app_mult
            app_mult_by_cid[cid] = app_mult
            reranked.append((s, row))

        reranked.sort(key=lambda pair: pair[0], reverse=True)

        # 5b. Two-stage local INT8 ONNX cross-encoder reranking with 2-window snippets
        #     & calibrated sigmoid × applicability multipliers (replaces blind min-max scaling, P2)
        top_rerank_logit: float | None = None
        if self._reranker is not None and len(reranked) > 1:
            pool_n = min(len(reranked), max(final_k * 2, self.settings.reranker_top_n))
            head = reranked[:pool_n]
            tail = reranked[pool_n:]
            passages = [
                build_reranker_passage(
                    effective_query,
                    str(r.get("doc_title") or ""),
                    str(r.get("heading_hierarchy") or ""),
                    str(r.get("content") or ""),
                    act_alias=str(r.get("act_alias") or ""),
                    jurisdiction=str(r.get("jurisdiction") or ""),
                    section_number=str(r.get("section_number") or ""),
                    article_number=str(r.get("article_number") or ""),
                )
                for _, r in head
            ]
            try:
                logits = self._reranker.score_pairs(effective_query, passages)
                top_rerank_logit = max(logits) if logits else None
                # Calibrated semantic abstention: if no exact provision was requested and the
                # cross-encoder rejects ALL candidates below the calibrated logit cutoff, abstain cleanly.
                if (
                    not has_exact_intent
                    and not concept_exact_ids
                    and not crossref_ids
                    and top_rerank_logit is not None
                    and top_rerank_logit < self.settings.reranker_abstain_logit
                ):
                    meta = {
                        "cache_hit": False,
                        "embedding_backend": self._embedding_backend,
                        "reranker_backend": self._reranker_backend,
                        "top_rerank_logit": round(top_rerank_logit, 3),
                        "abstained_reason": "low_cross_encoder_relevance",
                        "missing_exact_provisions": missing_exact_provisions,
                        "exact_fallback_used": bool(missing_exact_provisions),
                        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                        "exact_ms": round(t_exact_ms, 2),
                        "fts_ms": round(t_fts_ms, 2),
                        "vector_ms": round(t_vec_ms, 2),
                        "rerank_ms": round((time.perf_counter() - t_rerank0) * 1000, 2),
                        "exact_candidates": len(exact_ids),
                        "fts_candidates": len(fts_hits),
                        "vector_candidates": len(vec_hits),
                        "final_count": 0,
                        "top_score": 0.0,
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
                    return [], meta

                # Temperature-scaled sigmoid keeps true cross-encoder confidence (no blind [0,1] stretching!)
                ce_probs = OnnxCrossEncoderReranker.sigmoid_temp(logits, temperature=2.5)
                # Ratio-normalize RRF by max so weak candidates stay weak instead of collapsing blindly
                rrf_vals = [pair[0] for pair in head]
                max_rrf = max(max(rrf_vals), 1e-4)
                rrf_ratios = [rv / max_rrf for rv in rrf_vals]

                # Exact provision lookups stay anchored by domain/exact score; paraphrased queries lean on cross-encoder
                w_ce = 0.25 if (has_exact_intent or concept_exact_ids) else 0.65
                w_rrf = 1.0 - w_ce
                blended = []
                for (orig_s, row), rr_rat, ce_p in zip(head, rrf_ratios, ce_probs):
                    cid_r = str(row["chunk_id"])
                    # Clamp applicability multiplier gently in final fusion so penalties hold strictly
                    # while valid multi-bonus hits remain well-ordered
                    eff_mult = max(0.15, min(app_mult_by_cid.get(cid_r, 1.0), 1.85))
                    b_score = round(((w_rrf * rr_rat) + (w_ce * ce_p)) * eff_mult, 5)
                    sources.setdefault(cid_r, set()).add("cross_encoder")
                    blended.append((b_score, row))
                blended.sort(key=lambda pair: pair[0], reverse=True)
                reranked = blended + tail
            except Exception:
                pass

        # Diversify + Statutory Cross-Reference Pillar Assembly (P2):
        # When a cross-ref cluster fires (e.g. agreement-to-sell -> TPA + Registration + SRA),
        # reserve up to 1 slot per distinct pillar Act (preferring operative non-TOC chunks).
        max_per_doc = 3 if (analysis.exact_provisions or analysis.is_comparison) else 2
        per_doc: dict[str, int] = {}
        selected: list[tuple[float, dict[str, Any]]] = []
        selected_cids: set[str] = set()

        if pillar_acts and len(reranked) > 1:
            reserve_limit = max(1, min(len(pillar_acts), max(final_k - 2, 1)))
            reserved = 0
            for p_act in pillar_acts:
                if reserved >= reserve_limit:
                    break
                # First try top operative chunk from this pillar Act
                best_pair = None
                for s, row in reranked:
                    cid_c = str(row["chunk_id"])
                    if cid_c in selected_cids or str(row.get("act_alias") or "") != p_act:
                        continue
                    txt_c = (row.get("content") or "").strip()
                    if len(txt_c) < 160 or TOC_LINE_RE.search(txt_c[:400]):
                        continue
                    best_pair = (s, row)
                    break
                if best_pair:
                    s_b, row_b = best_pair
                    did_b = str(row_b["doc_id"])
                    cid_b = str(row_b["chunk_id"])
                    selected.append((s_b, row_b))
                    selected_cids.add(cid_b)
                    per_doc[did_b] = per_doc.get(did_b, 0) + 1
                    reserved += 1

        for s, row in reranked:
            if len(selected) >= final_k:
                break
            cid_c = str(row["chunk_id"])
            if cid_c in selected_cids:
                continue
            did = str(row["doc_id"])
            if per_doc.get(did, 0) >= max_per_doc:
                continue
            per_doc[did] = per_doc.get(did, 0) + 1
            selected.append((s, row))
            selected_cids.add(cid_c)
        # Re-sort selected by final score descending so [C1] is always highest-scoring evidence
        selected.sort(key=lambda pair: pair[0], reverse=True)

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
            "embedding_backend": self._embedding_backend,
            "reranker_backend": self._reranker_backend,
            "top_rerank_logit": round(top_rerank_logit, 3) if top_rerank_logit is not None else None,
            "latency_ms": round(total_ms, 2),
            "exact_ms": round(t_exact_ms, 2),
            "fts_ms": round(t_fts_ms, 2),
            "vector_ms": round(t_vec_ms, 2),
            "rerank_ms": round(t_rerank_ms, 2),
            "exact_candidates": len(exact_ids),
            "crossref_candidates": len(crossref_ids),
            "crossref_pillars": pillar_acts,
            "missing_exact_provisions": missing_exact_provisions,
            "exact_fallback_used": bool(missing_exact_provisions),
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
