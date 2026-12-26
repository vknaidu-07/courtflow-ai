"""Stage 8 (P3): Sentence-Level Claim Entailment Checker & LLM Judge.

Verifies whether individual legal claims emitted in an answer are genuinely
entailed by the cited <untrusted_legal_source> excerpts (and active AP State
Amendment overlays). Works in two modes:
  1. Fast deterministic mode (zero latency, always-on in chat/CI).
  2. LLM judge mode (uses configured ChatProvider, e.g. NVIDIA Nemotron, for
     semantic sentence-level SUPPORTED / PARTIAL / UNSUPPORTED / CONTRADICTED checks).
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.knowledge.models import RetrievedEvidence
from app.knowledge.rag_service import (
    CITATION_TOKEN_RE,
    PROVISION_MENTION_RE,
    verify_statutory_claims,
)
from app.providers.base import ChatProvider

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_SPLIT_LINE_OR_SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\[>\"'*(\-])|\n+")
_WORD_RE = re.compile(r"[a-z0-9]{3,}")
_OPERATIVE_LEGAL_RE = re.compile(
    r"\b(?:must|shall|requires?|required|compulsor(?:y|ily)|mandatory|barred|prohibited|"
    r"admissible|inadmissible|entitled|liable|punishable|imprisonment|fine|void|valid|"
    r"invalid|exempt|applies|governed|survives|enforceable|registrable|unregistered)\b",
    re.IGNORECASE,
)
_SKIP_LINE_RE = re.compile(
    r"^(?:>\s*\*\*Verification note|#{1,4}\s|\*\*Relevant provision\*\*|\*\*Why it applies\*\*|"
    r"\*\*What to check\*\*|\*\*Administrative section\*\*|\*\*Additional supporting references\*\*|"
    r"[-*]\s*\*\*Verify\b)",
    re.IGNORECASE,
)
_STOP = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
    "has", "have", "had", "does", "did", "can", "may", "must", "shall", "not",
    "into", "under", "about", "also", "only", "such", "when", "where", "which",
    "who", "will", "would", "could", "should", "been", "being", "than", "then",
    "they", "them", "their", "there", "these", "those", "very", "more", "most",
    "any", "all", "but", "its", "one", "two", "per", "act", "section", "rule",
    "article", "court", "law", "indian", "india", "andhra", "pradesh",
}
_NEG_TOKENS = {"not", "never", "no", "cannot", "inadmissible", "barred", "prohibited", "void", "invalid", "unregistered"}
_POS_TOKENS = {"must", "admissible", "valid", "enforceable", "allowed", "permitted", "entitled"}


def extract_verifiable_claims(answer_text: str, *, max_claims: int = 16) -> list[dict[str, Any]]:
    """Extract atomic legal claims worth verifying from a Markdown answer."""
    if not answer_text or not answer_text.strip():
        return []
    claims: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in _SPLIT_LINE_OR_SENT_RE.split(answer_text):
        s = re.sub(r"^\s*(?:[-*•]|\d+\.)\s+", "", raw.strip())
        s = re.sub(r"^\>\s*", "", s).strip()
        if len(s) < 28 or _SKIP_LINE_RE.match(raw.strip()):
            continue
        # Skip pure bold markdown heading lines
        if re.fullmatch(r"\*\*[^*]{2,80}\*\*:?", s):
            continue
        # Skip boilerplate verification disclaimers
        low = s.lower()
        if "verification note:" in low or "verify official ap gazette" in low:
            continue
        cids = [f"C{n}" for n in dict.fromkeys(CITATION_TOKEN_RE.findall(s))]
        has_prov = bool(PROVISION_MENTION_RE.search(s))
        has_op = bool(_OPERATIVE_LEGAL_RE.search(s))
        if not (cids or has_prov or has_op):
            continue
        key = re.sub(r"\W+", " ", low)[:120].strip()
        if key in seen:
            continue
        seen.add(key)
        claims.append({
            "sentence": s[:420],
            "citations": cids,
            "has_provision": has_prov,
        })
        if len(claims) >= max_claims:
            break
    return claims


def _overlap_ratio(sentence: str, source_text: str) -> float:
    clean_s = CITATION_TOKEN_RE.sub(" ", sentence.lower())
    s_toks = {t for t in _WORD_RE.findall(clean_s) if t not in _STOP}
    if not s_toks:
        return 1.0
    src_low = source_text.lower()
    hits = sum(1 for t in s_toks if t in src_low)
    return hits / len(s_toks)


def _compute_summary(verdicts: list[dict[str, Any]], judge_mode: str, judge_status: str, model: str = "") -> dict[str, Any]:
    total = len(verdicts)
    counts = {"SUPPORTED": 0, "PARTIAL": 0, "UNSUPPORTED": 0, "CONTRADICTED": 0}
    flagged: list[dict[str, Any]] = []
    for v in verdicts:
        lbl = str(v.get("verdict") or "UNSUPPORTED").upper()
        if lbl not in counts:
            lbl = "UNSUPPORTED"
        counts[lbl] += 1
        if lbl in ("UNSUPPORTED", "CONTRADICTED"):
            flagged.append(v)
    score = (
        round((counts["SUPPORTED"] + 0.5 * counts["PARTIAL"]) / total, 4)
        if total > 0
        else 1.0
    )
    return {
        "judge_mode": judge_mode,
        "judge_status": judge_status,
        "judge_model": model,
        "total_claims": total,
        "supported": counts["SUPPORTED"],
        "partial": counts["PARTIAL"],
        "unsupported": counts["UNSUPPORTED"],
        "contradicted": counts["CONTRADICTED"],
        "faithfulness_score": score,
        "all_supported": counts["UNSUPPORTED"] == 0 and counts["CONTRADICTED"] == 0,
        "flagged_claims": flagged,
        "claims": verdicts,
    }


def check_entailment_deterministic(
    answer_text: str,
    evidence: list[RetrievedEvidence],
    *,
    extra_overlay_text: str = "",
    max_claims: int = 16,
) -> dict[str, Any]:
    """
    Fast deterministic sentence-level grounding check (zero network/LLM cost).
    Flags cross-Act swaps, wrong/missing section numbers, invalid [C#] tags,
    and low lexical support against the cited excerpt(s) + overlay text.
    """
    claims = extract_verifiable_claims(answer_text, max_claims=max_claims)
    if not claims:
        return _compute_summary([], "deterministic", "ok")

    ev_by_id = {ev.citation_id: ev for ev in evidence}
    all_src_text = "\n".join(
        f"{ev.doc_title} {ev.heading_hierarchy} {ev.content[:2800]} {ev.parent_context[:700]}"
        for ev in evidence
    )
    if extra_overlay_text:
        all_src_text += "\n" + extra_overlay_text

    verdicts: list[dict[str, Any]] = []
    for cl in claims:
        sent = cl["sentence"]
        cids: list[str] = cl["citations"]
        invalid_cids = [c for c in cids if c not in ev_by_id]
        if invalid_cids:
            verdicts.append({
                "sentence": sent,
                "citations": cids,
                "verdict": "UNSUPPORTED",
                "reason": f"Invalid citation ID(s): {', '.join(invalid_cids)}",
            })
            continue

        # Check (Act, Provision, [C#]) tuple consistency on this specific sentence
        prov_res = verify_statutory_claims(sent, evidence)
        if prov_res.get("cross_act_mismatches"):
            verdicts.append({
                "sentence": sent,
                "citations": cids,
                "verdict": "CONTRADICTED",
                "reason": f"Cross-Act mismatch: {', '.join(prov_res['cross_act_mismatches'])}",
            })
            continue
        if prov_res["unverified"]:
            # Allow overlay-sourced provisions (e.g. AP Section 17(1)(g))
            overlay_low = (extra_overlay_text or "").lower()
            still_bad = [
                p for p in prov_res["unverified"]
                if not any(m.lower() in overlay_low for m in re.findall(r"\d+[a-z]?(?:\(\d+[a-z]?\))*", p.lower()))
            ]
            if still_bad:
                verdicts.append({
                    "sentence": sent,
                    "citations": cids,
                    "verdict": "UNSUPPORTED",
                    "reason": f"Unverified provision(s): {', '.join(still_bad)}",
                })
                continue

        if cids:
            src = "\n".join(
                f"{ev_by_id[c].doc_title} {ev_by_id[c].heading_hierarchy} {ev_by_id[c].content[:2800]} {ev_by_id[c].parent_context[:700]}"
                for c in cids
            )
            if extra_overlay_text:
                src += "\n" + extra_overlay_text
        else:
            src = all_src_text

        ov = _overlap_ratio(sent, src)
        if ov >= 0.45:
            verdict, reason = "SUPPORTED", f"token_overlap={ov:.2f}"
        elif ov >= 0.25:
            verdict, reason = "PARTIAL", f"token_overlap={ov:.2f}"
        else:
            verdict, reason = "UNSUPPORTED", f"low_token_overlap={ov:.2f}"
        verdicts.append({
            "sentence": sent,
            "citations": cids,
            "verdict": verdict,
            "reason": reason,
        })

    return _compute_summary(verdicts, "deterministic", "ok")


def parse_judge_json(raw_text: str) -> list[dict[str, Any]]:
    """Extract a JSON list of claim verdicts from an LLM judge response."""
    if not raw_text:
        raise ValueError("Empty judge output")
    cleaned = _THINK_RE.sub("", raw_text).strip()
    m_fence = _CODE_FENCE_RE.search(cleaned)
    if m_fence:
        cleaned = m_fence.group(1).strip()
    # Try direct JSON parse first
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict) and isinstance(parsed.get("claims"), list):
            return parsed["claims"]
    except json.JSONDecodeError:
        pass
    # Fallback: slice outermost [...] array
    lo = cleaned.find("[")
    hi = cleaned.rfind("]")
    if lo != -1 and hi > lo:
        parsed = json.loads(cleaned[lo : hi + 1])
        if isinstance(parsed, list):
            return parsed
    raise ValueError("Could not parse JSON array from judge output")


async def judge_entailment_async(
    query: str,
    answer_text: str,
    evidence: list[RetrievedEvidence],
    provider: ChatProvider,
    *,
    extra_overlay_text: str = "",
    max_claims: int = 12,
) -> dict[str, Any]:
    """
    Sentence-level LLM entailment judge (P3).
    Evaluates each atomic claim in answer_text strictly against the supplied
    <untrusted_legal_source> passages and optional state-amendment overlay notes.
    Falls back cleanly to deterministic summary if the judge call fails.
    """
    claims = extract_verifiable_claims(answer_text, max_claims=max_claims)
    if not claims:
        return _compute_summary([], "llm_judge", "ok", getattr(provider, "model", ""))

    # Build bounded source pack
    src_blocks: list[str] = []
    for ev in evidence:
        prov = ev.section_number or ev.article_number or ""
        src_blocks.append(
            f'<source id="{ev.citation_id}" doc="{ev.doc_title[:100]}" act="{ev.act_alias}" '
            f'provision="{prov}" page="{ev.page_start or "?"}">\n'
            f"{ev.content[:2200].strip()}\n"
            f"</source>"
        )
    if extra_overlay_text:
        src_blocks.append(f'<state_amendment_overlay>\n{extra_overlay_text[:1400].strip()}\n</state_amendment_overlay>')

    numbered_claims = "\n".join(
        f"{i}. {c['sentence']}" for i, c in enumerate(claims, start=1)
    )
    messages = [
        {
            "role": "system",
            "content": (
                "You are a strict Indian legal entailment auditor. "
                "Judge EACH numbered claim ONLY against the provided <source> blocks and optional <state_amendment_overlay>. "
                "Do NOT use outside memory to forgive missing facts, wrong Act names, or wrong section numbers.\n"
                "Verdicts:\n"
                "- SUPPORTED: Claim is fully entailed by the source(s) (right Act, right section, right legal rule).\n"
                "- PARTIAL: Core fact appears but claim overstates scope, omits a key exception/proviso, or lacks exact citation.\n"
                "- UNSUPPORTED: Claim adds a legal fact, section number, penalty, or deadline absent from the sources.\n"
                "- CONTRADICTED: Claim conflicts with the source text, flips negation, or attributes a section to the wrong Act.\n"
                "Return ONLY a JSON array (no prose, no markdown): "
                '[{"idx": 1, "verdict": "SUPPORTED|PARTIAL|UNSUPPORTED|CONTRADICTED", "reason": "short reason"}]'
            ),
        },
        {
            "role": "user",
            "content": (
                f"USER QUESTION: {query}\n\n"
                f"SOURCES:\n" + "\n\n".join(src_blocks) + "\n\n"
                f"CLAIMS TO AUDIT:\n{numbered_claims}"
            ),
        },
    ]

    try:
        res = await provider.chat(messages)
        rows = parse_judge_json(res.text)
        by_idx: dict[int, dict[str, Any]] = {}
        for r in rows:
            if not isinstance(r, dict):
                continue
            try:
                idx = int(r.get("idx", 0))
            except (TypeError, ValueError):
                continue
            if idx >= 1:
                by_idx[idx] = r

        verdicts: list[dict[str, Any]] = []
        for i, cl in enumerate(claims, start=1):
            jr = by_idx.get(i)
            if jr:
                v_lbl = str(jr.get("verdict") or "UNSUPPORTED").upper().strip()
                if v_lbl not in ("SUPPORTED", "PARTIAL", "UNSUPPORTED", "CONTRADICTED"):
                    v_lbl = "UNSUPPORTED"
                reason = str(jr.get("reason") or "")[:240]
            else:
                v_lbl, reason = "UNSUPPORTED", "judge_omitted_claim"
            verdicts.append({
                "sentence": cl["sentence"],
                "citations": cl["citations"],
                "verdict": v_lbl,
                "reason": reason,
            })
        return _compute_summary(verdicts, "llm_judge", "ok", res.model or getattr(provider, "model", ""))
    except Exception as exc:
        det = check_entailment_deterministic(answer_text, evidence, extra_overlay_text=extra_overlay_text, max_claims=max_claims)
        det["judge_status"] = f"fallback_error:{type(exc).__name__}"
        det["judge_model"] = getattr(provider, "model", "")
        return det
