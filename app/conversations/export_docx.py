"""Generate clean, formatted DOCX working drafts from Markdown replies."""

from __future__ import annotations

import io
import re
from datetime import date

from docx import Document
from docx.shared import Inches, Pt, RGBColor

from app.identity.models import Employee

INLINE_TOKEN_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)")
SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
LIST_NUM_RE = re.compile(r"^\s*\d+[.)]\s+(.*)$")
LIST_BULLET_RE = re.compile(r"^\s*[-*•]\s+(.*)$")
HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$")
HR_RE = re.compile(r"^\s*(?:---+|\*\*\*+|___+)\s*$")
TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$")


def safe_docx_filename(title: str) -> str:
    slug = SAFE_FILENAME_RE.sub("_", (title or "courtflow_draft").strip()).strip("._-")
    slug = slug[:80] or "courtflow_draft"
    if not slug.lower().endswith(".docx"):
        slug = f"{slug}.docx"
    return slug


def _append_inline_runs(paragraph, text: str) -> None:
    pos = 0
    for match in INLINE_TOKEN_RE.finditer(text):
        if match.start() > pos:
            paragraph.add_run(text[pos : match.start()])
        token = match.group(0)
        if token.startswith("**") and token.endswith("**"):
            run = paragraph.add_run(token[2:-2])
            run.bold = True
        elif token.startswith("`") and token.endswith("`"):
            run = paragraph.add_run(token[1:-1])
            run.font.name = "Consolas"
            run.font.size = Pt(9.5)
        elif token.startswith("*") and token.endswith("*"):
            run = paragraph.add_run(token[1:-1])
            run.italic = True
        pos = match.end()
    if pos < len(text):
        paragraph.add_run(text[pos:])


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _add_markdown_table(doc: Document, lines: list[str]) -> None:
    rows = [_split_table_row(line) for line in lines if not TABLE_SEP_RE.match(line)]
    if not rows:
        return
    col_count = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=col_count)
    table.style = "Table Grid"
    for r_idx, row in enumerate(rows):
        for c_idx in range(col_count):
            cell_text = row[c_idx] if c_idx < len(row) else ""
            cell = table.cell(r_idx, c_idx)
            cell.text = ""
            p = cell.paragraphs[0]
            _append_inline_runs(p, cell_text)
            if r_idx == 0:
                for run in p.runs:
                    run.bold = True


def build_draft_docx(
    title: str,
    content: str,
    employee: Employee,
    section: str = "",
    generated_on: date | None = None,
) -> bytes:
    doc = Document()

    for s in doc.sections:
        s.top_margin = Inches(0.8)
        s.bottom_margin = Inches(0.8)
        s.left_margin = Inches(0.85)
        s.right_margin = Inches(0.85)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)

    # Draft eyebrow
    eyebrow = doc.add_paragraph()
    er = eyebrow.add_run("COURTFLOW AI — WORKING DRAFT (NOT AN OFFICIAL COURT RECORD)")
    er.bold = True
    er.font.size = Pt(8.5)
    er.font.color.rgb = RGBColor(0x9B, 0x1C, 0x1C)
    eyebrow.paragraph_format.space_after = Pt(4)

    # Title
    heading = doc.add_heading(title.strip() or "CourtFlow Draft", level=1)
    heading.paragraph_format.space_after = Pt(4)

    # Officer metadata line
    today_str = (generated_on or date.today()).isoformat()
    meta_parts = [
        f"Prepared for: {employee.display_name} ({employee.designation})",
        f"Section: {section or employee.primary_section}",
        f"Date: {today_str}",
    ]
    meta_p = doc.add_paragraph()
    mr = meta_p.add_run("  |  ".join(meta_parts))
    mr.font.size = Pt(9)
    mr.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    meta_p.paragraph_format.space_after = Pt(12)

    lines = (content or "").splitlines()
    i = 0
    in_code_block = False
    code_lines: list[str] = []

    while i < len(lines):
        line = lines[i]

        if line.strip().startswith("```"):
            if not in_code_block:
                in_code_block = True
                code_lines = []
            else:
                in_code_block = False
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Inches(0.25)
                r = p.add_run("\n".join(code_lines))
                r.font.name = "Consolas"
                r.font.size = Pt(9)
            i += 1
            continue

        if in_code_block:
            code_lines.append(line)
            i += 1
            continue

        if not line.strip():
            i += 1
            continue

        if HR_RE.match(line):
            p = doc.add_paragraph()
            r = p.add_run("─" * 52)
            r.font.color.rgb = RGBColor(0xCC, 0xCC, 0xCC)
            i += 1
            continue

        # Markdown table block
        if "|" in line and i + 1 < len(lines) and TABLE_SEP_RE.match(lines[i + 1]):
            table_lines = [line]
            i += 1
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                table_lines.append(lines[i])
                i += 1
            _add_markdown_table(doc, table_lines)
            doc.add_paragraph().paragraph_format.space_after = Pt(4)
            continue

        h_match = HEADING_RE.match(line)
        if h_match:
            level = min(len(h_match.group(1)) + 1, 4)
            hp = doc.add_heading("", level=level)
            _append_inline_runs(hp, h_match.group(2).strip())
            i += 1
            continue

        b_match = LIST_BULLET_RE.match(line)
        if b_match:
            p = doc.add_paragraph(style="List Bullet")
            _append_inline_runs(p, b_match.group(1).strip())
            i += 1
            continue

        n_match = LIST_NUM_RE.match(line)
        if n_match:
            p = doc.add_paragraph(style="List Number")
            _append_inline_runs(p, n_match.group(1).strip())
            i += 1
            continue

        if line.lstrip().startswith(">"):
            quote_text = line.lstrip()[1:].strip()
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.3)
            _append_inline_runs(p, quote_text)
            for run in p.runs:
                run.italic = True
                run.font.color.rgb = RGBColor(0x44, 0x44, 0x44)
            i += 1
            continue

        p = doc.add_paragraph()
        _append_inline_runs(p, line.strip())
        i += 1

    # Footer disclaimer
    footer_p = doc.sections[0].footer.paragraphs[0]
    fr = footer_p.add_run(
        "Draft generated by CourtFlow AI. Verify citations and facts against original court records before official use."
    )
    fr.font.size = Pt(8)
    fr.font.color.rgb = RGBColor(0x77, 0x77, 0x77)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
