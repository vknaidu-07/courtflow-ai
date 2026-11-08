import io
import json
from pathlib import Path

import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import Workbook
import fitz  # PyMuPDF

from app.database import InMemoryDatabase
from app.identity.models import Employee
from app.main import create_app


@pytest.fixture
def test_setup(tmp_path):
    app = create_app(InMemoryDatabase())
    app.state.file_service.storage_root = tmp_path

    emp = Employee(
        "SIM-EMP005", "V. Prasad", "Junior Assistant",
        "Sri Venkateswara District Court", "Establishment",
        roles=["junior_assistant"]
    )
    app.state.auth_service.add_employee(emp, "dev-password")
    client = TestClient(app)
    client.post("/auth/login", json={"employee_id": "SIM-EMP005", "password": "dev-password"})
    return client, app, tmp_path


def create_sample_pdf(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 72), text)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def create_sample_docx(text: str, table_rows: list[list[str]] = None) -> bytes:
    doc = Document()
    doc.add_paragraph(text)
    if table_rows:
        table = doc.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for r_idx, row in enumerate(table_rows):
            for c_idx, val in enumerate(row):
                table.rows[r_idx].cells[c_idx].text = val
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def create_sample_xlsx(sheet_name: str, rows: list[list]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_phase_minus1_upload_and_extraction_matrix(test_setup):
    """Exit criterion: Test PDF, DOCX, XLSX, TXT uploads, extraction, and file record persistence."""
    client, app, _ = test_setup

    # 1. TXT upload
    txt_content = "Judicial Service Roster: Senior Assistant promotion list 2024.".encode("utf-8")
    res_txt = client.post("/files/upload", files={"file": ("roster.txt", io.BytesIO(txt_content), "text/plain")})
    assert res_txt.status_code == 200, res_txt.text
    file_txt = res_txt.json()
    assert "id" in file_txt
    assert file_txt["filename"] == "roster.txt"
    assert "promotion list 2024" in file_txt["extracted_text"]

    # 2. PDF upload
    pdf_bytes = create_sample_pdf("Bail Application No. 412/2024 in Crime No. 89/2024.")
    res_pdf = client.post("/files/upload", files={"file": ("bail_order.pdf", io.BytesIO(pdf_bytes), "application/pdf")})
    assert res_pdf.status_code == 200, res_pdf.text
    file_pdf = res_pdf.json()
    assert "Bail Application No. 412/2024" in file_pdf["extracted_text"]

    # 3. DOCX upload with tables
    docx_bytes = create_sample_docx(
        "Quarterly Arrears Summary",
        [["Case Type", "Pending"], ["Crl.A.", "45"], ["C.C.", "120"]]
    )
    res_docx = client.post("/files/upload", files={"file": ("arrears.docx", io.BytesIO(docx_bytes), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")})
    assert res_docx.status_code == 200, res_docx.text
    file_docx = res_docx.json()
    assert "Quarterly Arrears Summary" in file_docx["extracted_text"]
    assert "Crl.A." in file_docx["extracted_text"]

    # 4. XLSX upload
    xlsx_bytes = create_sample_xlsx(
        "Accounts",
        [["Voucher No", "Amount", "Head"], ["V-101", 15400, "Contingency"], ["V-102", 22000, "TA/DA"]]
    )
    res_xlsx = client.post("/files/upload", files={"file": ("vouchers.xlsx", io.BytesIO(xlsx_bytes), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert res_xlsx.status_code == 200, res_xlsx.text
    file_xlsx = res_xlsx.json()
    assert "V-101" in file_xlsx["extracted_text"]
    assert "15400" in file_xlsx["extracted_text"]


def test_phase_minus1_question_grounding_in_uploaded_file(test_setup):
    """Exit criterion: ask a question about an uploaded file, get an answer grounded in that file."""
    client, app, _ = test_setup

    pdf_bytes = create_sample_pdf("Confidential Notice: Court room 4 air conditioner repair budget approved for Rs 45,000.")
    upload_res = client.post("/files/upload", files={"file": ("ac_sanction.pdf", io.BytesIO(pdf_bytes), "application/pdf")})
    assert upload_res.status_code == 200
    file_id = upload_res.json()["id"]

    conv = client.post("/conversations", json={"title": "AC Budget Inquiry"}).json()
    res = client.post(
        f"/conversations/{conv['id']}/messages",
        json={"content": "What is the approved repair budget?", "file_ids": [file_id]},
    )
    assert res.status_code == 200

    tokens = [
        json.loads(line[6:])["content"]
        for line in res.text.splitlines()
        if line.startswith("data: ") and '"type": "token"' in line
    ]
    response_text = "".join(tokens)
    assert "ac_sanction.pdf" in response_text or "Analysis" in response_text


def test_phase_minus1_clean_error_recovery_on_invalid_uploads(test_setup):
    """Exit criterion: recover cleanly from invalid, oversized or spoofed uploads."""
    client, app, _ = test_setup

    # 1. Unsupported extension
    res = client.post(
        "/files/upload",
        files={"file": ("malicious.exe", io.BytesIO(b"MZ\x90\x00\x03\x00\x00\x00"), "application/octet-stream")},
    )
    assert res.status_code == 400
    assert "Unsupported file type" in res.json()["detail"]

    # 2. Content mismatch: fake PDF
    res = client.post(
        "/files/upload",
        files={"file": ("fake.pdf", io.BytesIO(b"This is not a real PDF at all!"), "application/pdf")},
    )
    assert res.status_code == 400
    assert "File content does not match its type" in res.json()["detail"]

    # 3. Oversized file (> 10 MB)
    large_payload = b"A" * (10 * 1024 * 1024 + 50)
    res = client.post(
        "/files/upload",
        files={"file": ("huge.txt", io.BytesIO(large_payload), "text/plain")},
    )
    assert res.status_code == 400
    assert "exceeds the 10 MB limit" in res.json()["detail"]


def test_phase_minus1_multiple_files_and_alias(test_setup):
    """Exit criterion: multiple files, endpoint aliases (/files and /files/upload), parameter names (file and upload)."""
    client, app, _ = test_setup

    # Test /files endpoint with 'upload' param
    r1 = client.post("/files", files={"upload": ("doc1.txt", io.BytesIO(b"Document 1 text"), "text/plain")})
    assert r1.status_code == 200
    id1 = r1.json()["id"]

    # Test /files/upload endpoint with 'file' param
    r2 = client.post("/files/upload", files={"file": ("doc2.txt", io.BytesIO(b"Document 2 text"), "text/plain")})
    assert r2.status_code == 200
    id2 = r2.json()["id"]

    # Attach both files in conversation
    conv = client.post("/conversations", json={"title": "Multi-file Test"}).json()
    res = client.post(
        f"/conversations/{conv['id']}/messages",
        json={"content": "Compare doc1 and doc2.", "file_ids": [id1, id2]},
    )
    assert res.status_code == 200
    tokens = [
        json.loads(line[6:])["content"]
        for line in res.text.splitlines()
        if line.startswith("data: ") and '"type": "token"' in line
    ]
    response_text = "".join(tokens)
    assert len(response_text) > 0

