from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from app.providers.base import ChatProvider


class OpenAICompatibleProvider(ChatProvider):
    """Provider adapter for OpenAI-compatible LLM endpoints (including FreeLLMAPI)."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str = "auto",
        timeout: float = 60.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        if not self.base_url.endswith("/v1"):
            self.endpoint = f"{self.base_url}/chat/completions"
        else:
            self.endpoint = f"{self.base_url}/chat/completions"

    async def stream_chat(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "temperature": 0.2,
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream(
                    "POST",
                    self.endpoint,
                    headers=headers,
                    json=payload,
                ) as response:
                    if response.status_code != 200:
                        error_body = await response.aread()
                        yield (
                            f"\n[AI Provider Error: HTTP {response.status_code} "
                            f"from {self.endpoint}: {error_body.decode('utf-8', errors='replace')}]"
                        )
                        return

                    async for line in response.aiter_lines():
                        line = line.strip()
                        if not line or not line.startswith("data: "):
                            continue
                        data = line[6:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk_data = json.loads(data)
                            choices = chunk_data.get("choices", [])
                            if choices:
                                delta = choices[0].get("delta", {})
                                content = delta.get("content")
                                if content:
                                    yield content
                        except json.JSONDecodeError:
                            continue
        except httpx.TimeoutException:
            yield f"\n[AI Provider Timeout: Request to model '{self.model}' timed out after {self.timeout}s.]"
        except httpx.RequestError as exc:
            yield f"\n[AI Provider Connection Error: Could not reach {self.endpoint} ({exc})]"

