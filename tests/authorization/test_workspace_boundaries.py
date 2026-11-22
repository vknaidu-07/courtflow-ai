import pytest
from fastapi.testclient import TestClient

from app.database import InMemoryDatabase
from app.identity.models import Employee
from app.main import create_app


@pytest.fixture
def setup(tmp_path):
    app = create_app(InMemoryDatabase())
    app.state.file_service.storage_root = tmp_path
    for employee_id, court in [("OWNER", "Court A"), ("PEER", "Court A"), ("FOREIGN", "Court B")]:
        app.state.auth_service.add_employee(Employee(employee_id, "Synthetic", "Junior Assistant",
            court, "Establishment", roles=["junior_assistant"]), "synthetic-password")

    def login(employee_id):
        client = TestClient(app)
        assert client.post("/auth/login", json={"employee_id": employee_id,
                                               "password": "synthetic-password"}).status_code == 200
        return client

    return app, login


def test_foreign_case_upload_is_rejected_before_bytes_or_metadata_are_written(setup):
    app, login = setup
    owner, peer = login("OWNER"), login("PEER")
    case = owner.post("/cases", json={"name": "Synthetic private workspace", "section": "Establishment"}).json()
    response = peer.post("/files/upload", data={"case_id": case["id"]},
                         files={"file": ("synthetic.txt", b"Private synthetic content", "text/plain")})
    assert response.status_code == 403
    assert app.state.file_service.files == []
    assert list(app.state.file_service.storage_root.iterdir()) == []


def test_private_same_section_file_cannot_be_downloaded_or_sent_to_model(setup):
    app, login = setup
    owner, peer = login("OWNER"), login("PEER")
    upload = owner.post("/files/upload", files={"file": ("synthetic.txt", b"SECRET-SYNTHETIC", "text/plain")}).json()
    assert owner.get(f"/files/{upload['id']}/download").status_code == 200
    assert peer.get(f"/files/{upload['id']}/download").status_code == 403
    conv = peer.post("/conversations", json={"title": "Synthetic boundary"}).json()
    response = peer.post(f"/conversations/{conv['id']}/messages", json={"content": "Read it", "file_ids": [upload["id"]]})
    assert response.status_code == 403
    assert "SECRET-SYNTHETIC" not in response.text
    assert app.state.conversation_service.messages == []


def test_explicit_section_sharing_still_obeys_court_and_clearance(setup):
    app, login = setup
    owner, peer, foreign = login("OWNER"), login("PEER"), login("FOREIGN")
    upload = owner.post("/files/upload", files={"file": ("synthetic.txt", b"SYNTHETIC", "text/plain")}).json()
    record = app.state.file_service.files[0]
    record["access_scope"] = "section"  # Trusted fixture, not a user-controlled upload field.
    assert peer.get(f"/files/{upload['id']}/download").status_code == 200
    assert foreign.get(f"/files/{upload['id']}/download").status_code == 403
    record["classification"] = "RESTRICTED"
    assert peer.get(f"/files/{upload['id']}/download").status_code == 403
    assert owner.get(f"/files/{upload['id']}/download").status_code == 403


def test_case_deleted_or_missing_is_not_an_upload_target(setup):
    _, login = setup
    owner = login("OWNER")
    case = owner.post("/cases", json={"name": "Synthetic", "section": "Establishment"}).json()
    assert owner.delete(f"/cases/{case['id']}").status_code == 200
    for case_id in [case["id"], "not-a-case"]:
        assert owner.post("/files/upload", data={"case_id": case_id},
            files={"file": ("synthetic.txt", b"Synthetic", "text/plain")}).status_code == 403


def test_case_section_cannot_be_changed_to_an_unassigned_section(setup):
    _, login = setup
    owner = login("OWNER")
    case = owner.post("/cases", json={"name": "Synthetic", "section": "Establishment"}).json()
    assert owner.patch(f"/cases/{case['id']}", json={"section": "Accounts"}).status_code == 403
    assert owner.get(f"/cases/{case['id']}").json()["section"] == "Establishment"
