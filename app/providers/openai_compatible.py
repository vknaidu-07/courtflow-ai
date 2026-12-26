from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from app.providers.base import ChatProvider, ProviderError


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
        self.endpoint = f"{self.base_url}/chat/completions"

    async def stream_chat(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "temperature": 0.1,
            "top_p": 0.9,
            "max_tokens": 1536,
        }
        if "integrate.api.nvidia.com" in self.base_url and "nemotron" in self.model.lower():
            payload["chat_template_kwargs"] = {"enable_thinking": False}

        received_content = False
        completed = False
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream(
                    "POST",
                    self.endpoint,
                    headers=headers,
                    json=payload,
                ) as response:
                    if response.status_code != 200:
                        raise ProviderError(
                            "http_error",
                            f"The AI service returned HTTP {response.status_code}. Please try again or check the provider configuration.",
                        )

                    async for line in response.aiter_lines():
                        line = line.strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            completed = True
                            break
                        try:
                            chunk_data = json.loads(data)
                            if not isinstance(chunk_data, dict) or chunk_data.get("error"):
                                raise ProviderError("invalid_response", "The AI service returned an invalid response. Please try again.")
                            choices = chunk_data.get("choices", [])
                            if choices:
                                if choices[0].get("finish_reason") is not None:
                                    completed = True
                                delta = choices[0].get("delta", {})
                                content = delta.get("content")
                                if content:
                                    received_content = True
                                    yield content
                        except json.JSONDecodeError:
                            raise ProviderError("invalid_response", "The AI service returned an invalid response. Please try again.") from None
        except httpx.TimeoutException:
            raise ProviderError("timeout", "The AI service timed out. Please try again.") from None
        except httpx.RequestError:
            raise ProviderError("connection_error", "Could not connect to the AI service. Check that it is running and try again.") from None
        if not received_content:
            raise ProviderError("empty_response", "The AI service returned no answer. Please try again.")
        if not completed:
            raise ProviderError("interrupted", "The AI response was interrupted. Please try again.")

