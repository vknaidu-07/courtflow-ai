from pydantic import BaseModel, Field


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", max_length=120)


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=12000)
    file_ids: list[str] = Field(default_factory=list)
