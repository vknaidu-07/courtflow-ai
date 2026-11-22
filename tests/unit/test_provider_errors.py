import json

import httpx
import pytest

from app.providers.base import ProviderError
from app.providers.openai_compatible import OpenAICompatibleProvider


@pytest.fixture
def provider(monkeypatch):
    client_class = httpx.AsyncClient

    def install(handler):
        transport = httpx.MockTransport(handler)
        monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs:
                            client_class(transport=transport, **kwargs))
        return OpenAICompatibleProvider("https://synthetic.invalid/v1", "synthetic-secret")

    return install


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 429, 503])
async def test_http_failures_are_safe_errors_not_success_tokens(provider, status):
    adapter = provider(lambda request: httpx.Response(status, text="private-upstream-details"))
    with pytest.raises(ProviderError) as error:
        await adapter.chat([{"role": "user", "content": "Synthetic request"}])
    assert error.value.code == "http_error"
    assert str(status) in str(error.value)
    assert "private-upstream" not in str(error.value)
    assert "synthetic-secret" not in str(error.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("exception,code", [
    (httpx.ReadTimeout, "timeout"), (httpx.ConnectError, "connection_error"),
])
async def test_connection_failures_are_safe_errors(provider, exception, code):
    def handler(request):
        raise exception("private-connection-details", request=request)

    with pytest.raises(ProviderError) as error:
        await provider(handler).chat([])
    assert error.value.code == code
    assert "private-connection" not in str(error.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("body,code", [
    ("data: [DONE]\n\n", "empty_response"),
    ('data: {"choices":[{"delta":{"content":"partial"}}]}\n\n', "interrupted"),
    ("data: broken-json\n\n", "invalid_response"),
    ('data: {"error":{"message":"private"}}\n\n', "invalid_response"),
])
async def test_bad_or_incomplete_stream_cannot_succeed(provider, body, code):
    adapter = provider(lambda request: httpx.Response(200, text=body))
    with pytest.raises(ProviderError) as error:
        await adapter.chat([])
    assert error.value.code == code


@pytest.mark.asyncio
async def test_valid_live_provider_stream_returns_real_tokens(provider):
    def handler(request):
        assert request.headers["Authorization"] == "Bearer synthetic-secret"
        assert json.loads(request.content)["stream"] is True
        return httpx.Response(200, text=(
            'data: {"choices":[{"delta":{"content":"Grounded answer"}}]}\n\n'
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
            'data: [DONE]\n\n'
        ))

    result = await provider(handler).chat([{"role": "user", "content": "Synthetic"}])
    assert result.text == "Grounded answer"
