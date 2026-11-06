import asyncio
from collections.abc import AsyncIterator

from app.providers.base import ChatProvider


class MockProvider(ChatProvider):
    model = "courtflow-mock-v1"

    async def stream_chat(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        user_text = messages[-1]["content"] if messages else ""
        response = (
            "DRAFT — SYNTHETIC — NOT AN OFFICIAL COURT RECORD\n\n"
            f"I received your instruction: {user_text}\n\n"
            "I can analyse the provided context and prepare a draft, but I cannot "
            "approve, sign, submit, or modify official records."
        )
        for word in response.split(" "):
            await asyncio.sleep(0)
            yield word + " "
