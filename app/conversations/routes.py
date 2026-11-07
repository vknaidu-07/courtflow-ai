import json
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.agent.orchestrator import Orchestrator
from app.auth.routes import get_current_employee
from app.errors import AuthorizationError
from app.identity.models import Employee
from app.conversations.schemas import ConversationCreate, MessageCreate

router = APIRouter(prefix="/conversations", tags=["conversations"])

APPROVAL_INTENT = re.compile(
    r"\b(?:approve|approval|approved|sign|signed|signing|sanction|sanctioned|"
    r"authorize|authorized|forward as approved|mark as sanctioned)\b",
    re.IGNORECASE,
)


def _conversation(request: Request, employee: Employee, conversation_id: str) -> dict:
    conversation = request.app.state.conversation_service.owned(employee, conversation_id)
    if not conversation:
        raise AuthorizationError
    return conversation


@router.get("")
def list_conversations(request: Request, employee: Employee = Depends(get_current_employee), q: str = "") -> list[dict]:
    return request.app.state.conversation_service.list(employee, q)


@router.post("")
def create_conversation(payload: ConversationCreate, request: Request, employee: Employee = Depends(get_current_employee)) -> dict:
    return request.app.state.conversation_service.create(employee, payload.title)


@router.get("/{conversation_id}/messages")
def get_messages(conversation_id: str, request: Request, employee: Employee = Depends(get_current_employee)) -> list[dict]:
    _conversation(request, employee, conversation_id)
    return request.app.state.conversation_service.history(employee, conversation_id)


@router.post("/{conversation_id}/messages")
async def send_message(
    conversation_id: str,
    payload: MessageCreate,
    request: Request,
    employee: Employee = Depends(get_current_employee),
) -> StreamingResponse:
    _conversation(request, employee, conversation_id)
    if APPROVAL_INTENT.search(payload.content):
        decision = request.app.state.policy_engine.evaluate(
            employee, "approve", resource_owner_id=employee.employee_id
        )
        if not decision.allowed:
            request.app.state.audit_service.record(
                "approval_attempt",
                employee.employee_id,
                {"decision": "deny", "reason": decision.reason},
            )
    service = request.app.state.conversation_service
    file_service = request.app.state.file_service
    policy_engine = request.app.state.policy_engine

    # Resolve and authorize attached files
    attached_files = []
    if payload.file_ids:
        for file_id in payload.file_ids:
            record = file_service.get(file_id, employee.employee_id)
            if not record:
                continue
            decision = policy_engine.evaluate(
                employee,
                "read",
                resource_section=record.get("section"),
                resource_type="file",
                resource_id=record.get("id"),
            )
            if decision.allowed:
                attached_files.append(record)
            else:
                request.app.state.audit_service.record(
                    "file_attachment_denied",
                    employee.employee_id,
                    {"decision": "deny", "resource_id": file_id, "reason": decision.reason},
                )

    history = service.history(employee, conversation_id)
    service.add_message(employee, conversation_id, "user", payload.content)
    messages = [{"role": item["role"], "content": item["content"]} for item in history]
    messages.append({"role": "user", "content": payload.content})
    orchestrator = Orchestrator(request.app.state.provider)

    async def events():
        parts: list[str] = []
        async for chunk in request.app.state.provider.stream_chat(
            orchestrator.build_messages(
                employee, messages[:-1], payload.content, attached_files
            )
        ):
            parts.append(chunk)
            yield f"data: {json.dumps({'type': 'token', 'content': chunk})}\n\n"
        content = "".join(parts)
        service.add_message(employee, conversation_id, "assistant", content)
        yield f"data: {json.dumps({'type': 'done'})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
