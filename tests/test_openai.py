# Copyright 2026-present Orbit Contributors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Deterministic contract tests for the OpenAI Responses adapter."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import pytest
from orbit_ai import (
    AIError,
    AIErrorCode,
    AIMessage,
    AIModel,
    AIToolDefinition,
    ChatRequest,
    ChatStreamEvent,
    FinishReason,
    MessageRole,
    ModelCapability,
    ResponseFormat,
    ToolChoice,
)
from pydantic import SecretStr, ValidationError

from orbit_ai_providers import OpenAIConfig, OpenAIProvider


class FakeResponses:
    def __init__(self, result: object) -> None:
        self.result = result
        self.payload: dict[str, object] | None = None

    async def create(self, **payload: Any) -> Any:
        self.payload = payload
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeClient:
    def __init__(self, result: object) -> None:
        self.responses = FakeResponses(result)
        self.closed = False

    async def close(self) -> None:
        self.closed = True


class FakeStream:
    def __init__(self, events: list[object]) -> None:
        self.events = events
        self.closed = False

    def __aiter__(self) -> AsyncIterator[object]:
        return self._iterate()

    async def _iterate(self) -> AsyncIterator[object]:
        for event in self.events:
            yield event

    async def close(self) -> None:
        self.closed = True


def _model(*capabilities: ModelCapability) -> AIModel:
    return AIModel(
        provider="openai",
        model_id="test-model",
        display_name="Test Model",
        context_window=8192,
        capabilities=frozenset({ModelCapability.CHAT, *capabilities}),
    )


def _config() -> OpenAIConfig:
    return OpenAIConfig(api_key=SecretStr("private-test-key"))


def test_chat_maps_request_and_normalizes_response() -> None:
    response = SimpleNamespace(
        id="resp-1",
        model="test-model",
        status="completed",
        output_text="Hello from the model.",
        output=(),
        usage=SimpleNamespace(input_tokens=3, output_tokens=4),
        created_at=1_797_984_000,
    )
    client = FakeClient(response)
    provider = OpenAIProvider(
        _config(),
        [_model(ModelCapability.CHAT, ModelCapability.STRUCTURED_OUTPUT)],
        client=client,
    )
    request = ChatRequest(
        model_id="test-model",
        messages=(AIMessage(role=MessageRole.USER, content="Hello"),),
        response_format=ResponseFormat.JSON,
    )

    result = asyncio.run(provider.get_model("test-model").chat(request))

    assert result.message.content == "Hello from the model."
    assert result.finish_reason is FinishReason.STOP
    assert result.usage is not None and result.usage.total_tokens == 7
    assert client.responses.payload is not None
    assert client.responses.payload["model"] == "test-model"
    assert client.responses.payload["text"] == {"format": {"type": "json_object"}}


def test_tool_request_maps_to_responses_function_tools() -> None:
    response = SimpleNamespace(
        id="resp-tool",
        model="test-model",
        status="completed",
        output_text="",
        output=(
            SimpleNamespace(
                type="function_call",
                call_id="call-1",
                name="lookup_order",
                arguments='{"order_id":"123"}',
            ),
        ),
        usage=None,
        created_at=None,
    )
    client = FakeClient(response)
    provider = OpenAIProvider(_config(), [_model(ModelCapability.TOOL_CALLING)], client=client)
    tool = AIToolDefinition(
        name="lookup_order",
        description="Find an order.",
        input_schema={"type": "object", "properties": {"order_id": {"type": "string"}}},
    )
    request = ChatRequest(
        model_id="test-model",
        messages=(AIMessage(role=MessageRole.USER, content="Find order 123"),),
        tools=(tool,),
        tool_choice=ToolChoice.REQUIRED,
    )

    result = asyncio.run(provider.get_model("test-model").chat(request))

    assert result.finish_reason is FinishReason.TOOL_CALL
    assert result.message.tool_calls[0].arguments == {"order_id": "123"}
    assert client.responses.payload is not None
    assert client.responses.payload["tool_choice"] == "required"

    call = AIMessage(
        role=MessageRole.ASSISTANT,
        tool_calls=(result.message.tool_calls[0],),
    )
    followup = ChatRequest(
        model_id="test-model",
        messages=(
            AIMessage(role=MessageRole.USER, content="Find order 123"),
            call,
            AIMessage(role=MessageRole.TOOL, content="Order found", tool_call_id="call-1"),
        ),
    )
    payload = provider.get_model("test-model")._request_payload(followup)
    assert payload["input"][-1] == {
        "type": "function_call_output",
        "call_id": "call-1",
        "output": "Order found",
    }


def test_rate_limit_error_is_normalized_without_provider_message() -> None:
    class RateLimitError(Exception):
        status_code = 429

    client = FakeClient(RateLimitError("account=secret response body"))
    provider = OpenAIProvider(_config(), [_model()], client=client)
    request = ChatRequest(
        model_id="test-model",
        messages=(AIMessage(role=MessageRole.USER, content="Hello"),),
    )

    with pytest.raises(AIError) as error:
        asyncio.run(provider.get_model("test-model").chat(request))

    assert error.value.info.code is AIErrorCode.RATE_LIMITED
    assert "secret" not in str(error.value)
    assert error.value.info.retryable


def test_stream_yields_text_and_final_reason_then_closes_stream() -> None:
    stream = FakeStream(
        [
            SimpleNamespace(type="response.created", response=SimpleNamespace(id="resp-stream")),
            SimpleNamespace(
                type="response.output_text.delta",
                response_id="resp-stream",
                delta="hello",
            ),
            SimpleNamespace(
                type="response.completed",
                response=SimpleNamespace(id="resp-stream", status="completed", output=()),
            ),
        ]
    )
    client = FakeClient(stream)
    provider = OpenAIProvider(
        _config(),
        [_model(ModelCapability.CHAT, ModelCapability.STREAMING)],
        client=client,
    )
    request = ChatRequest(
        model_id="test-model",
        messages=(AIMessage(role=MessageRole.USER, content="Hello"),),
    )

    async def collect() -> list[object]:
        return [event async for event in provider.get_model("test-model").stream(request)]

    events = asyncio.run(collect())

    assert len(events) == 2
    assert isinstance(events[0], ChatStreamEvent)
    assert isinstance(events[1], ChatStreamEvent)
    assert events[0].text_delta == "hello"
    assert events[1].finish_reason is FinishReason.STOP
    assert stream.closed


def test_stream_cleanup_errors_are_normalized_without_provider_details() -> None:
    class FailingCloseStream(FakeStream):
        async def close(self) -> None:
            raise ValueError("private provider cleanup detail")

    stream = FailingCloseStream(
        [
            SimpleNamespace(
                type="response.completed",
                response=SimpleNamespace(id="resp-stream", status="completed", output=()),
            )
        ]
    )
    client = FakeClient(stream)
    provider = OpenAIProvider(
        _config(),
        [_model(ModelCapability.CHAT, ModelCapability.STREAMING)],
        client=client,
    )
    request = ChatRequest(
        model_id="test-model",
        messages=(AIMessage(role=MessageRole.USER, content="Hello"),),
    )

    async def collect() -> list[object]:
        return [event async for event in provider.get_model("test-model").stream(request)]

    with pytest.raises(AIError) as error:
        asyncio.run(collect())

    assert error.value.info.code is AIErrorCode.UNAVAILABLE
    assert "private provider cleanup detail" not in str(error.value)


def test_provider_does_not_close_an_injected_client() -> None:
    client = FakeClient(object())
    provider = OpenAIProvider(_config(), [_model()], client=client)

    asyncio.run(provider.aclose())

    assert not client.closed


def test_config_masks_api_key_in_representation() -> None:
    assert "private-test-key" not in repr(_config())


def test_config_rejects_an_empty_secret() -> None:
    with pytest.raises(ValidationError, match="api_key must not be empty"):
        OpenAIConfig(api_key=SecretStr("   "))
