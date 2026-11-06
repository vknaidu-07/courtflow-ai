from collections.abc import AsyncIterator
from dataclasses import dataclass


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
