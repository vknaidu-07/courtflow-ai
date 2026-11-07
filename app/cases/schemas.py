from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field, field_validator


class CaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    description: str = Field(default="", max_length=1000)
    category: str = Field(default="", max_length=100)
    section: str = Field(min_length=1, max_length=100)
    reference_number: str | None = Field(default=None, max_length=100)
    priority: str = Field(default="medium")
    status: str = Field(default="active")

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("Case name cannot be empty")
        return clean

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, v: str) -> str:
        allowed = {"low", "medium", "high", "urgent"}
        lowered = v.lower().strip()
        if lowered not in allowed:
            return "medium"
        return lowered

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        allowed = {"active", "completed", "archived"}
        lowered = v.lower().strip()
        if lowered not in allowed:
            return "active"
        return lowered


class CaseUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=150)
    description: str | None = Field(default=None, max_length=1000)
    category: str | None = Field(default=None, max_length=100)
    section: str | None = Field(default=None, max_length=100)
    reference_number: str | None = Field(default=None, max_length=100)
    priority: str | None = None
    status: str | None = None
    is_pinned: bool | None = None
    is_archived: bool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        clean = v.strip()
        if not clean:
            raise ValueError("Case name cannot be empty")
        return clean

