import json
import pytest
from fastapi.testclient import TestClient

from app.database import InMemoryDatabase
from app.identity.models import Employee
from app.main import create_app


@pytest.fixture
def case_mgmt_setup(tmp_path):
    app = create_app(InMemoryDatabase())
    app.state.file_service.storage_root = tmp_path

    emp1 = Employee(
        "SIM-EMP005", "V. Prasad", "Junior Assistant",
        "Sri Venkateswara District Court", "Establishment",
        roles=["junior_assistant"],
    )
    emp2 = Employee(
        "SIM-EMP006", "S. Madhavi", "Superintendent",
        "Sri Venkateswara District Court", "Accounts",
        roles=["superintendent"],
    )
    app.state.auth_service.add_employee(emp1, "dev-password")
    app.state.auth_service.add_employee(emp2, "dev-password")

    client1 = TestClient(app)
    client1.post("/auth/login", json={"employee_id": "SIM-EMP005", "password": "dev-password"})

    client2 = TestClient(app)
    client2.post("/auth/login", json={"employee_id": "SIM-EMP006", "password": "dev-password"})

    return client1, client2, app


def test_case_lifecycle(case_mgmt_setup):
    client1, client2, app = case_mgmt_setup

    # 1. Create Case
    create_res = client1.post(
        "/cases",
        json={
            "name": "November Leave Processing",
            "description": "Scrutiny of leave applications for Nov 2026",
            "category": "Establishment",
            "section": "Establishment",
            "priority": "high",
        },
    )
    assert create_res.status_code == 200
    case = create_res.json()
    case_id = case["id"]
    assert case["name"] == "November Leave Processing"
    assert case["status"] == "active"
    assert case["priority"] == "high"
    assert case["is_pinned"] is False
    assert case["is_archived"] is False

    # 2. Get Case details
    get_res = client1.get(f"/cases/{case_id}")
    assert get_res.status_code == 200
    assert get_res.json()["name"] == "November Leave Processing"

    # 3. Rename & update Case
    patch_res = client1.patch(
        f"/cases/{case_id}",
        json={"name": "Establishment — November Leave Processing", "description": "Updated description"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["name"] == "Establishment — November Leave Processing"

    # 4. Pin Case
    pin_res = client1.post(f"/cases/{case_id}/pin", json={"is_pinned": True})
    assert pin_res.status_code == 200
    assert pin_res.json()["is_pinned"] is True

    # 5. Archive Case
    arch_res = client1.post(f"/cases/{case_id}/archive")
    assert arch_res.status_code == 200
    assert arch_res.json()["is_archived"] is True
    assert arch_res.json()["status"] == "archived"

    # Excluded from active list by default
    active_cases = client1.get("/cases").json()
    assert not any(c["id"] == case_id for c in active_cases)

    # Included when include_archived=true
    arch_cases = client1.get("/cases?include_archived=true").json()
    assert any(c["id"] == case_id for c in arch_cases)

    # 6. Restore Case
    restore_res = client1.post(f"/cases/{case_id}/restore")
    assert restore_res.status_code == 200
    assert restore_res.json()["is_archived"] is False


def test_conversation_inside_case_and_movement(case_mgmt_setup):
    client1, _, _ = case_mgmt_setup

    # Create Case
    case = client1.post("/cases", json={"name": "Leave Scrutiny", "section": "Establishment"}).json()
    case_id = case["id"]

    # Create conversation inside Case
    conv1 = client1.post("/conversations", json={"title": "Leave Review 1", "case_id": case_id}).json()
    assert conv1["case_id"] == case_id

    # Create unassigned conversation
    conv2 = client1.post("/conversations", json={"title": "Unassigned Note"}).json()
    assert conv2["case_id"] is None

    # Verify case conversation listing
    case_convs = client1.get(f"/cases/{case_id}/conversations").json()
    assert len(case_convs) == 1
    assert case_convs[0]["id"] == conv1["id"]

    # Verify unassigned listing
    unassigned = client1.get("/conversations?unassigned_only=true").json()
    assert any(c["id"] == conv2["id"] for c in unassigned)
    assert not any(c["id"] == conv1["id"] for c in unassigned)

    # Move conv2 into the Case
    move_res = client1.post(f"/conversations/{conv2['id']}/move", json={"case_id": case_id})
    assert move_res.status_code == 200
    assert move_res.json()["case_id"] == case_id

    case_convs_after = client1.get(f"/cases/{case_id}/conversations").json()
    assert len(case_convs_after) == 2

    # Move conv1 back to Unassigned
    move_back = client1.post(f"/conversations/{conv1['id']}/move", json={"case_id": None})
    assert move_back.status_code == 200
    assert move_back.json()["case_id"] is None


def test_conversation_pin_archive_delete_safeguards(case_mgmt_setup):
    client1, _, _ = case_mgmt_setup

    conv = client1.post("/conversations", json={"title": "Important Attendance Review"}).json()
    conv_id = conv["id"]

    # Pin
    pin_res = client1.post(f"/conversations/{conv_id}/pin", json={"is_pinned": True})
    assert pin_res.status_code == 200
    assert pin_res.json()["is_pinned"] is True

    pinned_list = client1.get("/conversations?pinned_only=true").json()
    assert len(pinned_list) == 1
    assert pinned_list[0]["id"] == conv_id

    # Unpin
    unpin_res = client1.post(f"/conversations/{conv_id}/unpin")
    assert unpin_res.status_code == 200
    assert unpin_res.json()["is_pinned"] is False

    # Archive
    arch_res = client1.post(f"/conversations/{conv_id}/archive")
    assert arch_res.status_code == 200
    assert arch_res.json()["is_archived"] is True

    # Excluded from active list
    active_convs = client1.get("/conversations").json()
    assert not any(c["id"] == conv_id for c in active_convs)

    # Included in archived list
    all_convs = client1.get("/conversations?include_archived=true").json()
    assert any(c["id"] == conv_id for c in all_convs)

    # Restore
    rest_res = client1.post(f"/conversations/{conv_id}/restore")
    assert rest_res.status_code == 200
    assert rest_res.json()["is_archived"] is False

    # Delete (soft-delete safeguard)
    del_res = client1.delete(f"/conversations/{conv_id}")
    assert del_res.status_code == 200
    assert del_res.json()["message"] == "Conversation deleted successfully"

    # Must no longer appear in normal listing
    convs_after_del = client1.get("/conversations?include_archived=true").json()
    assert not any(c["id"] == conv_id for c in convs_after_del)


def test_case_deletion_detaches_conversations_safely(case_mgmt_setup):
    client1, _, _ = case_mgmt_setup

    # Create Case
    case = client1.post("/cases", json={"name": "Temporary Inquiry", "section": "Establishment"}).json()
    case_id = case["id"]

    # Create two conversations inside this Case
    c1 = client1.post("/conversations", json={"title": "Inquiry Note A", "case_id": case_id}).json()
    c2 = client1.post("/conversations", json={"title": "Inquiry Note B", "case_id": case_id}).json()

    # Soft delete the Case
    del_case = client1.delete(f"/cases/{case_id}")
    assert del_case.status_code == 200

    # Case must no longer appear in active cases
    cases = client1.get("/cases").json()
    assert not any(c["id"] == case_id for c in cases)

    # Safeguard check: Associated conversations must NOT be destroyed!
    # They are safely detached to Unassigned
    unassigned = client1.get("/conversations?unassigned_only=true").json()
    unassigned_ids = [c["id"] for c in unassigned]
    assert c1["id"] in unassigned_ids
    assert c2["id"] in unassigned_ids


def test_security_isolation_between_employees(case_mgmt_setup):
    client1, client2, _ = case_mgmt_setup

    # Client1 creates Case
    case1 = client1.post("/cases", json={"name": "Establishment Secret Case", "section": "Establishment"}).json()
    case_id = case1["id"]

    # Client2 cannot access Client1's Case
    get_res = client2.get(f"/cases/{case_id}")
    assert get_res.status_code == 404

    # Client2 cannot update Client1's Case
    patch_res = client2.patch(f"/cases/{case_id}", json={"name": "Hacked Title"})
    assert patch_res.status_code == 404

    # Client2 cannot delete Client1's Case
    del_res = client2.delete(f"/cases/{case_id}")
    assert del_res.status_code == 404

    # Client2 listing does not show Client1's Case
    client2_cases = client2.get("/cases").json()
    assert not any(c["id"] == case_id for c in client2_cases)


def test_unified_search_across_cases_and_conversations(case_mgmt_setup):
    client1, _, _ = case_mgmt_setup

    # Create cases and conversations
    case = client1.post("/cases", json={"name": "Section 138 Bench Research", "section": "Establishment"}).json()
    conv = client1.post("/conversations", json={"title": "Dishonour of Cheque Summary", "case_id": case["id"]}).json()

    # Search for "Bench" -> finds case
    s1 = client1.get("/search?q=Bench").json()
    assert len(s1["cases"]) == 1
    assert s1["cases"][0]["name"] == "Section 138 Bench Research"

    # Search for "Cheque" -> finds conversation
    s2 = client1.get("/search?q=Cheque").json()
    assert len(s2["conversations"]) == 1
    assert s2["conversations"][0]["title"] == "Dishonour of Cheque Summary"


def test_case_context_passed_to_agent(case_mgmt_setup):
    client1, _, app = case_mgmt_setup

    case = client1.post(
        "/cases",
        json={
            "name": "Medical Reimbursement Review",
            "section": "Establishment",
            "category": "Accounts",
            "description": "Scrutiny of hospital bills",
        },
    ).json()

    conv = client1.post("/conversations", json={"title": "Bill Scrutiny", "case_id": case["id"]}).json()

    # Send a message inside the Case
    res = client1.post(
        f"/conversations/{conv['id']}/messages",
        json={"content": "Check this medical claim against policy guidelines", "file_ids": []},
    )
    assert res.status_code == 200

    # Ensure conversation updated activity on Case
    case_after = client1.get(f"/cases/{case['id']}").json()
    assert case_after["last_activity_at"] is not None


def test_independent_chat_flow_and_remove_from_case(case_mgmt_setup):
    client1, _, _ = case_mgmt_setup

    # 1. Create a normal chat without choosing or creating any Case
    conv = client1.post("/conversations", json={}).json()
    conv_id = conv["id"]
    assert conv["case_id"] is None
    assert conv["title"] == "New conversation"

    # 2. Appears in Recents (unassigned)
    recents = client1.get("/conversations?unassigned_only=true").json()
    assert any(c["id"] == conv_id for c in recents)

    # 3. Contextual title is generated on first meaningful message
    msg_res = client1.post(
        f"/conversations/{conv_id}/messages",
        json={"content": "Summarize this resume of junior clerk", "file_ids": []},
    )
    assert msg_res.status_code == 200
    updated_conv = client1.get(f"/conversations/{conv_id}").json()
    assert "Resume" in updated_conv["title"]

    # 4. Rename chat
    rename_res = client1.patch(f"/conversations/{conv_id}", json={"title": "Junior Clerk Candidate Profile"})
    assert rename_res.status_code == 200
    renamed = rename_res.json()
    assert renamed["title"] == "Junior Clerk Candidate Profile"
    assert renamed["is_manually_renamed"] is True

    # 5. Pin and unpin
    client1.post(f"/conversations/{conv_id}/pin", json={"is_pinned": True})
    assert client1.get(f"/conversations/{conv_id}").json()["is_pinned"] is True
    client1.post(f"/conversations/{conv_id}/unpin")
    assert client1.get(f"/conversations/{conv_id}").json()["is_pinned"] is False

    # 6. Create a Case and move this conversation into it
    case = client1.post("/cases", json={"name": "Establishment Recruitment 2026", "section": "Establishment"}).json()
    case_id = case["id"]

    move_res = client1.post(f"/conversations/{conv_id}/move", json={"case_id": case_id})
    assert move_res.status_code == 200
    assert move_res.json()["case_id"] == case_id

    # 7. Disappears from unassigned Recents
    recents_after = client1.get("/conversations?unassigned_only=true").json()
    assert not any(c["id"] == conv_id for c in recents_after)

    # 8. Appears inside the selected Case
    case_convs = client1.get(f"/cases/{case_id}/conversations").json()
    assert any(c["id"] == conv_id for c in case_convs)

    # 9. Remove from Case via /remove-from-case endpoint
    remove_res = client1.post(f"/conversations/{conv_id}/remove-from-case")
    assert remove_res.status_code == 200
    assert remove_res.json()["case_id"] is None

    # 10. Returns to normal Recents
    recents_restored = client1.get("/conversations?unassigned_only=true").json()
    assert any(c["id"] == conv_id for c in recents_restored)

    # 11. Creating a normal New Chat does NOT inherit the case
    new_chat = client1.post("/conversations", json={}).json()
    assert new_chat["case_id"] is None


def test_composer_multiline_and_empty_validation(case_mgmt_setup):
    client1, _, _ = case_mgmt_setup

    conv = client1.post("/conversations", json={}).json()

    # Empty message should be rejected
    empty_res = client1.post(f"/conversations/{conv['id']}/messages", json={"content": "", "file_ids": []})
    assert empty_res.status_code == 422

    # Multiline message should be accepted and processed cleanly
    multiline_text = "Line 1: Scrutiny instruction\nLine 2: Check rules\nLine 3: Provide draft"
    res = client1.post(f"/conversations/{conv['id']}/messages", json={"content": multiline_text, "file_ids": []})
    assert res.status_code == 200

    history = client1.get(f"/conversations/{conv['id']}/messages").json()
    user_msg = next((m for m in history if m["role"] == "user"), None)
    assert user_msg is not None
    assert "Line 1" in user_msg["content"]
    assert "Line 2" in user_msg["content"]


