from collections.abc import AsyncIterator
from dataclasses import dataclass


class ProviderError(Exception):
    """A provider failure with a safe, user-facing message and stable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ProviderResult:
    text: str
    model: str
    usage: dict[str, int]


class ChatProvider:
    model = "courtflow-mock"

    async def stream_chat(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        raise NotImplementedError

    async def chat(self, messages: list[dict[str, str]]) -> ProviderResult:
        chunks: list[str] = []
        async for chunk in self.stream_chat(messages):
            chunks.append(chunk)
        text = "".join(chunks)
        return ProviderResult(text, self.model, {"input_tokens": 0, "output_tokens": len(text.split())})


class UnavailableProvider(ChatProvider):
    model = "unavailable"

    async def stream_chat(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        raise ProviderError("not_configured", "AI is not configured. Set the AI endpoint and API key, then restart the server.")
        yield  # Make this an async iterator without producing a success token.
