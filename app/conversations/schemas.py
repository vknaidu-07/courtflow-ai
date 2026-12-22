from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", max_length=120)
    case_id: str | None = None


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    case_id: str | None = None
    is_pinned: bool | None = None
    is_archived: bool | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, v: str | None) -> str | None:
        if v is None:
            return None
        clean = v.strip()
        if not clean:
            raise ValueError("Title cannot be empty")
        return clean


class MoveConversation(BaseModel):
    case_id: str | None = None


class PinConversation(BaseModel):
    is_pinned: bool = True


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=12000)
    file_ids: list[str] = Field(default_factory=list)


class ExportDocxRequest(BaseModel):
    content: str = Field(min_length=1, max_length=100000)
    title: str = Field(default="CourtFlow Draft", max_length=160)
