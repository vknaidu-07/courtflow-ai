"""Stage 3: Structure-Aware Legal Chunking with Parent-Child Context Preservation."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from app.knowledge.act_aliases import detect_act_alias
from app.knowledge.models import DocumentChunk, KnowledgeDocument
from app.knowledge.quality import ExtractedPage

# Structural boundary patterns (ordered from macro -> micro)
CHAPTER_RE = re.compile(r"^\s*((?:CHAPTER|PART|ORDER|SCHEDULE)\s+[IVXLC\d]+(?:[A-Z])?(?:[\s.:—\-]+[^\n]{0,100})?)\s*$", re.IGNORECASE)
# Footnote / IndiaCode amendment-history lines that start with "<num>. " — must NEVER become section_number!
FOOTNOTE_LINE_RE = re.compile(
    r"^\s*\d+[A-Z]?\.\s+(?:"
    r"(?:Subs|Ins|Omitted|Rep|Re-numbered|Renumbered|Added|Substituted|Inserted|Amended|See|Cf)\b|"
    r"(?:The\s+)?(?:proviso|words?|figures?|clause|sub-section|section|explanation|entry|item|brackets?|letter)\b.{0,80}\b(?:subs|ins|omitted|rep|added)\b|"
    r"w\.e\.f\.|"
    r"S\.O\.\s*\d|"
    r"G\.S\.R\.\s*\d|"
    r"Vide\s+|"
    r"Notification\s+No\.|"
    r"Corrigendum\b|"
    r"Act\s+\d+\s+of\s+\d{4}\s*,\s*s\.|"
    r"The\s+[A-Z][^\n]{0,70}\(Amendment\)\s+Act,\s+\d{4}|"
    r"Short\s+title\s+and\s+commencement\s*$"
    r")",
    re.IGNORECASE,
)
# Section/Article/Rule headings typical in India Code bare acts & AP Rules of Practice
# Supports inline em-dash definitions ("54. “Sale” defined.—..."), "53A. Part performance.—...", "17(1A). ..."
SECTION_RE = re.compile(
    r"^\s*(?:\d+\s*\[)*(?:(?P<kind>Article|ARTICLE|Rule|RULE|Section|SECTION)\s+)?"
    r"(?P<num>\d+[A-Z]{0,2}(?:\(\d+[A-Z]?\))?)\.\s*"
    r"(?P<heading>[\"“‘A-Z][^\n]{2,150})"
)
ARTICLE_RE = re.compile(
    r"^\s*(?:\d+\s*\[)*(?:Article\s+)?(?P<num>\d+[A-Z]{0,2})\.\s*(?P<heading>[\"“‘A-Z][^\n]{3,140})"
)
RULE_RE = re.compile(
    r"^\s*(?:Rule|RULE)\s+(?P<num>\d+[A-Z]{0,2}(?:\([a-z0-9]+\))?)[\s.:\—\-]+(?P<heading>[^\n]{0,120})$"
)
ORDER_RULE_RE = re.compile(
    r"^\s*(?:ORDER\s+[IVXLC\d]+|Rule\s+\d+[A-Z]?)\b[^\n]{0,90}$", re.IGNORECASE
)
JUDGMENT_PARA_RE = re.compile(r"^\s*(\d{1,4})\.\s+(?=[A-Z\"'])")


def estimate_tokens(text: str) -> int:
    # Fast, deterministic approximation (~4 chars/token for English legal prose, ~2.5 for Indic)
    if not text:
        return 0
    return max(1, len(text) // 4)


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()[:24]


@dataclass
class _Block:
    level: str            # chapter | section | paragraph | schedule
    section_number: str
    article_number: str
    heading: str
    chapter_ctx: str
    page_start: int
    page_end: int
    text: str
    char_start: int
    char_end: int
    paragraph_id: str = ""


def _split_oversized_text(text: str, target_tokens: int, max_tokens: int, overlap_tokens: int) -> list[str]:
    """
    Split a long legal section/block along subsection/proviso/paragraph boundaries first.
    Never cuts mid-sentence unless a single line itself exceeds max_tokens.
    """
    if estimate_tokens(text) <= max_tokens:
        return [text]

    # Prefer splitting before subsections "(1)", "(2)", "Provided that", "Explanation", or blank lines
    parts = re.split(
        r"\n(?=\s*(?:\(\d+\)|\(\w\)\s|Provided\s+that|Explanation\b|Illustration\b|\n))",
        text,
    )
    parts = [p.strip() for p in parts if p.strip()]
    if len(parts) <= 1:
        parts = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    if len(parts) <= 1:
        # Hard fallback on word boundaries
        target_chars = target_tokens * 4
        overlap_chars = overlap_tokens * 4
        out: list[str] = []
        pos = 0
        n = len(text)
        while pos < n:
            end = min(n, pos + target_chars)
            if end < n:
                sp = text.rfind(" ", pos + target_chars // 2, end)
                if sp > pos:
                    end = sp
            seg = text[pos:end].strip()
            if seg:
                out.append(seg)
            if end >= n:
                break
            pos = max(pos + 1, end - overlap_chars)
        return out

    chunks: list[str] = []
    cur: list[str] = []
    cur_tok = 0
    for p in parts:
        ptok = estimate_tokens(p)
        if ptok > max_tokens:
            if cur:
                chunks.append("\n".join(cur).strip())
                cur, cur_tok = [], 0
            chunks.extend(_split_oversized_text(p, target_tokens, max_tokens, overlap_tokens))
            continue
        if cur and cur_tok + ptok > target_tokens:
            joined = "\n".join(cur).strip()
            chunks.append(joined)
            # Small context overlap: keep last paragraph if it's short
            if overlap_tokens > 0 and estimate_tokens(cur[-1]) <= overlap_tokens * 2:
                cur = [cur[-1], p]
                cur_tok = estimate_tokens(cur[0]) + ptok
            else:
                cur = [p]
                cur_tok = ptok
        else:
            cur.append(p)
            cur_tok += ptok
    if cur:
        chunks.append("\n".join(cur).strip())
    return chunks


def _is_judgment(doc: KnowledgeDocument) -> bool:
    dt = (doc.document_type + " " + doc.category).lower()
    return "judgment" in dt or "case law" in dt


def _is_constitution(doc: KnowledgeDocument) -> bool:
    return "constitution" in doc.title.lower()


def _is_statute_or_rule(doc: KnowledgeDocument) -> bool:
    dt = (doc.document_type + " " + doc.category + " " + doc.title).lower()
    return any(k in dt for k in ("act", "code", "sanhita", "adhiniyam", "rule", "rules", "standing order", "gazette", "regulation"))


def _detect_line_boundary(line: str, is_const: bool, is_judg: bool, is_stat: bool) -> tuple[str, str, str, str] | None:
    """Return (kind, section_num, article_num, heading) if line starts a legal unit."""
    s = line.strip()
    if not s:
        return None
    if len(s) > 190 and "—" not in s[:110] and ".-" not in s[:110]:
        return None
    mc = CHAPTER_RE.match(s)
    if mc:
        return ("chapter", "", "", mc.group(1).strip()[:120])

    # Never promote IndiaCode amendment/footnote lines (e.g. "8. Subs. by s. 15, ibid.") to section anchors!
    if FOOTNOTE_LINE_RE.match(s) or re.search(r"\b(?:subs\.|ins\.|omitted|rep\.)\s+by\b|\bibid\.", s[:140], re.IGNORECASE):
        return None

    # Ignore bare State-amendment notes embedded inline inside Central Acts (e.g. "Amendment of section 6.-")
    if is_const:
        ma = ARTICLE_RE.match(s)
        if ma and not re.match(r"^\d{4}$", ma.group("num")):
            num = ma.group("num")
            if 1 <= int(re.match(r"\d+", num).group(0)) <= 400:
                return ("section", "", num, f"Article {num}. {ma.group('heading').strip()[:100]}")

    if is_stat:
        mr = RULE_RE.match(s)
        if mr:
            num = mr.group("num")
            hd = mr.group("heading").strip()[:100]
            return ("section", num, "", f"Rule {num}. {hd}".strip())
        ms = SECTION_RE.match(s)
        if ms:
            num = ms.group("num")
            hd_raw = ms.group("heading").strip()
            # Reject obvious non-section prose lines (e.g. "12. This Act applies..." without em-dash)
            # Only require em-dash/short heading look when line is long (> 115 chars)
            if len(s) > 115 and "—" not in hd_raw[:85] and ".-" not in hd_raw[:85] and ":-" not in hd_raw[:85]:
                return None
            nval = int(re.match(r"\d+", num).group(0))
            if 1 <= nval <= 600:
                kind = (ms.group("kind") or "Section").capitalize()
                hd = hd_raw[:100]
                if kind == "Article":
                    return ("section", "", num, f"Article {num}. {hd}")
                return ("section", num, "", f"{kind} {num}. {hd}")

    if is_judg:
        mp = JUDGMENT_PARA_RE.match(s)
        if mp:
            return ("paragraph", "", "", f"Para {mp.group(1)}")

    return None


def validate_chunk_metadata(chunks: list[DocumentChunk]) -> dict[str, int]:
    """Post-extraction audit of section/article tagging quality for one document."""
    footnote_tagged = 0
    empty_nums = 0
    seen_nums: dict[str, int] = {}
    for c in chunks:
        num = c.section_number or c.article_number
        if not num:
            empty_nums += 1
            continue
        seen_nums[num] = seen_nums.get(num, 0) + 1
        if len(c.content) < 260 and re.search(r"\b(?:subs\.|ins\.|omitted|rep\.)\s+by\b|\bibid\.", c.content, re.IGNORECASE):
            footnote_tagged += 1
    dup_nums = sum(1 for v in seen_nums.values() if v > 3)
    return {
        "total_chunks": len(chunks),
        "empty_number_chunks": empty_nums,
        "footnote_tagged_chunks": footnote_tagged,
        "high_duplicate_numbers": dup_nums,
    }


def chunk_document(
    doc: KnowledgeDocument,
    pages: list[ExtractedPage],
    *,
    target_tokens: int = 550,
    max_tokens: int = 850,
    min_tokens: int = 60,
    overlap_tokens: int = 80,
) -> list[DocumentChunk]:
    """
    Produce structure-aware, page-mapped parent-child chunks for one document.
    Only indexes non-empty readable pages; never invents section or page numbers.
    """
    if not pages:
        return []

    act_alias = detect_act_alias(f"{doc.title} {doc.act_or_rule_name}")
    is_const = _is_constitution(doc)
    is_judg = _is_judgment(doc)
    is_stat = _is_statute_or_rule(doc)

    # First pass: collect structural blocks across pages with exact page_start / page_end
    blocks: list[_Block] = []
    cur_chapter = ""
    cur_level = "paragraph"
    cur_sec = ""
    cur_art = ""
    cur_heading = doc.title[:100]
    cur_lines: list[str] = []
    cur_p_start: int | None = None
    cur_p_end: int | None = None
    cur_char_start = 0
    cursor = 0

    def flush() -> None:
        nonlocal cur_lines, cur_p_start, cur_p_end, cur_char_start
        txt = "\n".join(cur_lines).strip()
        if txt and cur_p_start is not None:
            blocks.append(
                _Block(
                    level=cur_level,
                    section_number=cur_sec,
                    article_number=cur_art,
                    heading=cur_heading,
                    chapter_ctx=cur_chapter,
                    page_start=cur_p_start,
                    page_end=cur_p_end or cur_p_start,
                    text=txt,
                    char_start=cur_char_start,
                    char_end=cursor,
                    paragraph_id=cur_heading if is_judg and cur_heading.startswith("Para ") else "",
                )
            )
        cur_lines = []
        cur_p_start = None
        cur_p_end = None

    for pg in pages:
        if pg.is_empty or not pg.text.strip():
            continue
        lines = pg.text.split("\n")
        for line in lines:
            cursor += len(line) + 1
            b = _detect_line_boundary(line, is_const, is_judg, is_stat)
            if b:
                kind, snum, anum, hd = b
                if kind == "chapter":
                    flush()
                    cur_chapter = hd
                    cur_level = "chapter"
                    cur_sec = ""
                    cur_art = ""
                    cur_heading = hd
                    cur_char_start = cursor
                    cur_p_start = pg.page_num
                    cur_p_end = pg.page_num
                    cur_lines.append(line)
                    continue
                if kind == "section":
                    # Avoid splitting on tiny numbered table-of-contents lines unless we have real body
                    flush()
                    cur_level = "section"
                    cur_sec = snum
                    cur_art = anum
                    cur_heading = hd
                    cur_char_start = cursor
                    cur_p_start = pg.page_num
                    cur_p_end = pg.page_num
                    cur_lines.append(line)
                    continue
                if kind == "paragraph" and is_judg:
                    # Group small judgment paragraphs gently: flush only if current block already substantial
                    if sum(len(x) for x in cur_lines) > target_tokens * 3:
                        flush()
                        cur_level = "paragraph"
                        cur_sec = ""
                        cur_art = ""
                        cur_heading = hd
                        cur_char_start = cursor
                        cur_p_start = pg.page_num
                        cur_p_end = pg.page_num
            if cur_p_start is None:
                cur_p_start = pg.page_num
                cur_char_start = cursor
            cur_p_end = pg.page_num
            cur_lines.append(line)
    flush()

    if not blocks:
        return []

    # Second pass: merge tiny adjacent blocks (e.g. TOC / short headers) inside same chapter
    merged: list[_Block] = []
    for blk in blocks:
        if (
            merged
            and estimate_tokens(blk.text) < min_tokens
            and estimate_tokens(merged[-1].text) + estimate_tokens(blk.text) <= target_tokens
            and blk.chapter_ctx == merged[-1].chapter_ctx
            and not blk.section_number
            and not blk.article_number
        ):
            merged[-1].text += "\n" + blk.text
            merged[-1].page_end = max(merged[-1].page_end, blk.page_end)
            merged[-1].char_end = blk.char_end
        else:
            merged.append(blk)

    # Third pass: emit parent-child DocumentChunk records
    out_chunks: list[DocumentChunk] = []
    seq = 0
    for blk in merged:
        h_parts = [doc.title[:80]]
        if blk.chapter_ctx and blk.chapter_ctx != blk.heading:
            h_parts.append(blk.chapter_ctx[:80])
        if blk.heading and blk.heading != doc.title[:100]:
            h_parts.append(blk.heading[:110])
        heading_hierarchy = " > ".join(h_parts)

        sub_parts = _split_oversized_text(blk.text, target_tokens, max_tokens, overlap_tokens)
        parent_id: str | None = None

        if len(sub_parts) > 1:
            # Create compact parent summary/anchor chunk for context expansion
            seq += 1
            parent_id = f"{doc.doc_id}-C{seq:05d}"
            parent_text = (blk.text[: min(len(blk.text), max_tokens * 4)]).strip()
            out_chunks.append(
                DocumentChunk(
                    chunk_id=parent_id,
                    doc_id=doc.doc_id,
                    document_version=doc.current_version,
                    parent_chunk_id=None,
                    chunk_level=blk.level if blk.level in ("chapter", "section", "schedule", "form") else "paragraph",
                    section_number=blk.section_number,
                    article_number=blk.article_number,
                    act_alias=act_alias,
                    heading_hierarchy=heading_hierarchy,
                    page_start=blk.page_start,
                    page_end=blk.page_end,
                    paragraph_id=blk.paragraph_id,
                    char_offset_start=blk.char_start,
                    char_offset_end=blk.char_end,
                    token_estimate=estimate_tokens(parent_text),
                    content=parent_text,
                    jurisdiction=doc.jurisdiction,
                    effective_date=doc.effective_date,
                    current_status=doc.current_status,
                    access_classification=doc.access_classification,
                    court_unit=doc.court_unit,
                    section_scope=doc.section_scope,
                    quality_flags=list(doc.quality_flags),
                    content_hash=_hash_text(parent_text),
                )
            )
            for p_idx, sp in enumerate(sub_parts, start=1):
                seq += 1
                cid = f"{doc.doc_id}-C{seq:05d}"
                out_chunks.append(
                    DocumentChunk(
                        chunk_id=cid,
                        doc_id=doc.doc_id,
                        document_version=doc.current_version,
                        parent_chunk_id=parent_id,
                        chunk_level="subsection" if blk.level == "section" else "paragraph",
                        section_number=blk.section_number,
                        article_number=blk.article_number,
                        act_alias=act_alias,
                        heading_hierarchy=heading_hierarchy,
                        page_start=blk.page_start,
                        page_end=blk.page_end,
                        paragraph_id=f"{blk.paragraph_id or 'part'}.{p_idx}",
                        char_offset_start=blk.char_start,
                        char_offset_end=blk.char_end,
                        token_estimate=estimate_tokens(sp),
                        content=sp,
                        jurisdiction=doc.jurisdiction,
                        effective_date=doc.effective_date,
                        current_status=doc.current_status,
                        access_classification=doc.access_classification,
                        court_unit=doc.court_unit,
                        section_scope=doc.section_scope,
                        quality_flags=list(doc.quality_flags),
                        content_hash=_hash_text(sp),
                    )
                )
        else:
            sp = sub_parts[0]
            if estimate_tokens(sp) < 8:
                continue
            seq += 1
            cid = f"{doc.doc_id}-C{seq:05d}"
            out_chunks.append(
                DocumentChunk(
                    chunk_id=cid,
                    doc_id=doc.doc_id,
                    document_version=doc.current_version,
                    parent_chunk_id=None,
                    chunk_level=blk.level if blk.level in ("chapter", "section", "schedule", "form") else "paragraph",
                    section_number=blk.section_number,
                    article_number=blk.article_number,
                    act_alias=act_alias,
                    heading_hierarchy=heading_hierarchy,
                    page_start=blk.page_start,
                    page_end=blk.page_end,
                    paragraph_id=blk.paragraph_id,
                    char_offset_start=blk.char_start,
                    char_offset_end=blk.char_end,
                    token_estimate=estimate_tokens(sp),
                    content=sp,
                    jurisdiction=doc.jurisdiction,
                    effective_date=doc.effective_date,
                    current_status=doc.current_status,
                    access_classification=doc.access_classification,
                    court_unit=doc.court_unit,
                    section_scope=doc.section_scope,
                    quality_flags=list(doc.quality_flags),
                    content_hash=_hash_text(sp),
                )
            )

    # Fourth pass: validate metadata and flag any residual footnote contamination
    audit = validate_chunk_metadata(out_chunks)
    if audit["footnote_tagged_chunks"] > 0:
        flag = f"footnote_tagged:{audit['footnote_tagged_chunks']}"
        if flag not in doc.quality_flags:
            doc.quality_flags.append(flag)
    if audit["high_duplicate_numbers"] > 0:
        flag = f"dup_section_nums:{audit['high_duplicate_numbers']}"
        if flag not in doc.quality_flags:
            doc.quality_flags.append(flag)

    return out_chunks
