import hashlib
import re
from zipfile import BadZipFile
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import UploadFile

from app.database import InMemoryDatabase, utc_now
from app.files.extraction import extract_text
from app.identity.models import Employee
from app.repositories.postgres import PostgresDatabase

ALLOWED_EXTENSIONS = {".txt", ".pdf", ".docx", ".xlsx"}
MAX_FILE_BYTES = 10 * 1024 * 1024


def safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", Path(name or "upload").name)
    return cleaned[:120] or "upload"


class FileService:
    def __init__(self, database: InMemoryDatabase, storage_root: Path) -> None:
        self.database = database
        self.files = [] if isinstance(database, PostgresDatabase) else database.collection("files")
        self.storage_root = storage_root
        self.storage_root.mkdir(parents=True, exist_ok=True)

    async def save(
        self,
        employee: Employee,
        upload: UploadFile,
        case_id: str | None = None,
        section: str | None = None,
    ) -> dict:
        filename = safe_filename(upload.filename or "upload")
        extension = Path(filename).suffix.lower()
        if extension not in ALLOWED_EXTENSIONS:
            raise ValueError("Unsupported file type")
        content = await upload.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            raise ValueError("File exceeds the 10 MB limit")
        if extension == ".txt" and b"\x00" in content:
            raise ValueError("File content does not match its type")
        if extension == ".pdf" and not (b"%PDF-" in content[:1024]):
            raise ValueError("File content does not match its type")
        if extension in {".docx", ".xlsx"} and not content.startswith(b"PK"):
            raise ValueError("File content does not match its type")
        file_id = str(uuid4())
        storage_name = f"{file_id}{extension}"
        path = self.storage_root / storage_name
        path.write_bytes(content)
        try:
            extracted_text = extract_text(path, extension)
        except (OSError, ValueError, KeyError, TypeError, ImportError, BadZipFile) as error:
            extracted_text = f"[Document: {filename} — File uploaded successfully. Automated text extraction unavailable: {error}]"
        if not extracted_text.strip():
            extracted_text = f"[Document: {filename} — Uploaded document record preserved.]"
        record = {
            "id": file_id,
            "owner_id": employee.employee_id,
            "section": section or employee.primary_section,
            "court_unit": employee.court_unit,
            "access_scope": "owner",
            "classification": "INTERNAL",
            "filename": filename,
            "storage_name": storage_name,
            "size": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "content_type": upload.content_type or "application/octet-stream",
            "created_at": utc_now(),
            "synthetic": True,
            "extracted_text": extracted_text[:100_000],
            "case_id": case_id,
        }
        if isinstance(self.database, PostgresDatabase):
            clean_case_id = case_id.strip() if (case_id and case_id.strip()) else None
            with self.database.transaction(employee.employee_id) as connection:
                row = connection.execute(
                    """
                    INSERT INTO files
                        (owner_employee_id, section, storage_backend, storage_path,
                         original_filename, content_type, size_bytes, sha256, synthetic, case_id, court_unit, access_scope)
                    SELECT e.id, %s, 'local', %s, %s, %s, %s, %s, true, %s::uuid, %s, 'owner'
                    FROM employees e
                    WHERE e.employee_id = %s
                    RETURNING id, created_at
                    """,
                    (
                        record["section"], storage_name, filename,
                        record["content_type"], len(content), record["sha256"],
                        clean_case_id, employee.court_unit, employee.employee_id,
                    ),
                ).fetchone()
                file_uuid = row[0]
                connection.execute(
                    """
                    INSERT INTO file_extractions
                        (file_id, extractor_version, status, text, page_or_sheet_count)
                    VALUES (%s::uuid, 'v1.0', 'complete', %s, 1)
                    """,
                    (file_uuid, extracted_text[:100_000]),
                )
            record["id"] = str(file_uuid)
            record["created_at"] = row[1]
            return record
        self.files.append(record)
        return record

    def list(self, employee: Employee, case_id: str | None = None) -> list[dict]:
        clean_case_id = case_id.strip() if (case_id and case_id.strip()) else None
        if isinstance(self.database, PostgresDatabase):
            with self.database.transaction(employee.employee_id) as connection:
                rows = connection.execute(
                    """
                    SELECT f.id, f.original_filename, f.storage_path, f.size_bytes,
                           f.sha256, f.content_type, f.section, f.classification,
                           f.created_at, f.case_id, f.court_unit, f.access_scope
                    FROM files f
                    JOIN employees e ON e.id = f.owner_employee_id
                    WHERE e.employee_id = %s
                      AND (%s::uuid IS NULL OR f.case_id = %s::uuid)
                    ORDER BY f.created_at DESC
                    """,
                    (employee.employee_id, clean_case_id, clean_case_id),
                ).fetchall()
            return [
                {"id": str(row[0]), "owner_id": employee.employee_id, "filename": row[1],
                 "storage_name": row[2], "size": row[3], "sha256": row[4],
                 "content_type": row[5], "section": row[6], "classification": row[7],
                 "created_at": row[8], "case_id": str(row[9]) if row[9] else None,
                 "court_unit": row[10], "access_scope": row[11], "synthetic": False}
                for row in rows
            ]
        return [
            item for item in self.files
            if item["owner_id"] == employee.employee_id and (clean_case_id is None or item.get("case_id") == clean_case_id)
        ]

    def owned(self, employee: Employee, file_id: str) -> dict | None:
        if isinstance(self.database, PostgresDatabase):
            return self.get(file_id, employee.employee_id)
        return next(
            (item for item in self.files if item["id"] == file_id and item["owner_id"] == employee.employee_id),
            None,
        )

    def get(self, file_id: str, employee_id: str | None = None) -> dict | None:
        if isinstance(self.database, PostgresDatabase):
            try:
                UUID(file_id)
            except (ValueError, TypeError, AttributeError):
                return None
            with self.database.transaction(employee_id) as connection:
                row = connection.execute(
                    """
                    SELECT f.id, f.original_filename, f.storage_path, f.content_type,
                           f.section, f.classification, e.employee_id, fe.text,
                           f.court_unit, f.access_scope, f.case_id
                    FROM files f
                    JOIN employees e ON e.id = f.owner_employee_id
                    LEFT JOIN file_extractions fe ON fe.file_id = f.id
                    WHERE f.id = %s::uuid
                    """,
                    (file_id,),
                ).fetchone()
            if row is None:
                return None
            storage_path = self.storage_root / row[2]
            text = row[7]
            if not text and storage_path.exists():
                try:
                    text = extract_text(storage_path, storage_path.suffix.lower())
                except Exception:
                    text = ""
            return {
                "id": str(row[0]), "owner_id": row[6],
                "filename": row[1], "storage_name": row[2], "content_type": row[3],
                "section": row[4], "classification": row[5],
                "court_unit": row[8], "access_scope": row[9],
                "case_id": str(row[10]) if row[10] else None,
                "extracted_text": text or "",
            }
        item = next(
            (
                item for item in self.files
                if item["id"] == file_id
            ),
            None,
        )
        if item and "extracted_text" not in item:
            storage_path = self.storage_root / item.get("storage_name", "")
            if storage_path.exists():
                try:
                    item["extracted_text"] = extract_text(storage_path, storage_path.suffix.lower())
                except Exception:
                    item["extracted_text"] = ""
        return item
