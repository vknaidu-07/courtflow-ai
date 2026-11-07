from __future__ import annotations

from pathlib import Path


def extract_text(path: Path, extension: str) -> str:
    ext = extension.lower()
    if ext == ".txt":
        return path.read_text(encoding="utf-8", errors="replace")

    if ext == ".pdf":
        text_parts: list[str] = []
        try:
            import fitz  # PyMuPDF

            doc = fitz.open(path)
            for page_idx, page in enumerate(doc, start=1):
                page_text = page.get_text().strip()
                if page_text:
                    text_parts.append(f"--- [Page {page_idx}] ---\n{page_text}")
                else:
                    text_parts.append(f"--- [Page {page_idx}] --- (Scanned / Image Page)")
            doc.close()
        except Exception:
            from pypdf import PdfReader

            reader = PdfReader(path)
            for page_idx, page in enumerate(reader.pages, start=1):
                p_text = (page.extract_text() or "").strip()
                if p_text:
                    text_parts.append(f"--- [Page {page_idx}] ---\n{p_text}")
                else:
                    text_parts.append(f"--- [Page {page_idx}] --- (Scanned / Image Page)")

        result = "\n\n".join(text_parts).strip()
        if not result or not result.replace("(Scanned / Image Page)", "").replace("---", "").strip():
            return f"[Document: {path.name} — PDF file uploaded. Document record preserved without selectable text layer.]"
        return result

    if ext == ".docx":
        from docx import Document

        doc = Document(path)
        parts: list[str] = []

        # Extract paragraphs
        for paragraph in doc.paragraphs:
            if paragraph.text.strip():
                parts.append(paragraph.text.strip())

        # Extract tables formatted as clean tables
        for table in doc.tables:
            table_lines: list[str] = []
            for row in table.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                if any(cells):
                    table_lines.append("| " + " | ".join(cells) + " |")
            if table_lines:
                parts.append("\n".join(table_lines))

        result = "\n\n".join(parts).strip()
        if not result:
            return f"[Document: {path.name} — Word Document (.docx) uploaded. File structure preserved.]"
        return result

    if ext == ".xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        sheet_parts: list[str] = []
        for sheet in workbook.worksheets:
            sheet_rows = []
            for row in sheet.iter_rows(values_only=True):
                if any(v is not None for v in row):
                    row_str = " | ".join("" if v is None else str(v).strip() for v in row)
                    sheet_rows.append(f"| {row_str} |")
            if sheet_rows:
                sheet_parts.append(f"--- [Sheet: {sheet.title}] ---\n" + "\n".join(sheet_rows))

        result = "\n\n".join(sheet_parts).strip()
        if not result:
            return f"[Document: {path.name} — Excel Workbook (.xlsx) uploaded. Empty or header-only spreadsheet.]"
        return result

    raise ValueError(f"Unsupported file type: {extension}")
