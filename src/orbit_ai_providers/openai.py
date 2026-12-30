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
"""OpenAI Responses API adapter implementing Orbit AI's chat contracts."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime
from importlib import import_module
from typing import Any, Protocol, cast

from orbit_ai import (
    AIError,
    AIErrorCode,
    AIErrorInfo,
    AIMessage,
    AIModel,
    AIToolCall,
    ChatRequest,
    ChatResponse,
    ChatStreamEvent,
    FinishReason,
    MessageRole,
    ModelCapability,
    ModelProvider,
    ResponseFormat,
    TokenUsage,
)
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, SecretStr, field_validator


class OpenAIConfig(BaseModel):
    """Validated OpenAI client settings; credentials stay masked in model representations."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    api_key: SecretStr
    base_url: AnyHttpUrl | None = None
    timeout_seconds: float = Field(default=30.0, gt=0.0, le=600.0)

    @field_validator("api_key")
    @classmethod
    def _require_non_empty_key(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("api_key must not be empty")
        return value


class _ResponsesEndpoint(Protocol):
    async def create(self, **kwargs: Any) -> Any:
        """Create one response or return a streamed response iterator."""


class _OpenAIClient(Protocol):
    responses: _ResponsesEndpoint

    async def close(self) -> None:
        """Release SDK-owned HTTP connections."""


class OpenAIProvider(ModelProvider):
    """Construct OpenAI model adapters with one shared asynchronous client."""

    def __init__(
        self,
        config: OpenAIConfig,
        models: Sequence[AIModel],
        *,
        client: _OpenAIClient | None = None,
    ) -> None:
        """Create a provider; an injected client remains owned by its caller."""
        model_list = tuple(models)
        if not model_list:
            raise ValueError("OpenAIProvider needs at least one configured model.")
        if any(model.provider != "openai" for model in model_list):
            raise ValueError("Every model in OpenAIProvider must use provider='openai'.")
        if len({model.model_id for model in model_list}) != len(model_list):
            raise ValueError("OpenAIProvider model identifiers must be unique.")

        self._config = config
        self._owns_client = client is None
        self._client = self._create_client(config) if client is None else client
        self._models = {model.model_id: model for model in model_list}

    @property
    def name(self) -> str:
        """Return the stable provider identifier."""
        return "openai"

    def list_models(self) -> Sequence[AIModel]:
        """Return the locally configured models without making a provider request."""
        return tuple(self._models.values())

    def get_model(self, model_id: str) -> OpenAIResponsesModel:
        """Return a model adapter for one configured model identifier."""
        try:
            model = self._models[model_id]
        except KeyError:
            raise AIError(
                AIErrorInfo(
                    code=AIErrorCode.INVALID_REQUEST,
                    message="The requested OpenAI model is not configured.",
                )
            ) from None
        return OpenAIResponsesModel(self._client, model)

    async def aclose(self) -> None:
        """Close the SDK client when this provider created and owns it."""
        if self._owns_client:
            await self._client.close()

    @staticmethod
    def _create_client(config: OpenAIConfig) -> _OpenAIClient:
        try:
            sdk = import_module("openai")
        except ImportError as exc:
            raise RuntimeError(
                "Install orbit-ai-providers[openai] to use the OpenAI adapter."
            ) from exc

        options: dict[str, object] = {
            "api_key": config.api_key.get_secret_value(),
            "timeout": config.timeout_seconds,
            "max_retries": 0,
        }
        if config.base_url is not None:
            options["base_url"] = str(config.base_url)
        client_type = sdk.AsyncOpenAI
        return cast(_OpenAIClient, client_type(**options))


class OpenAIResponsesModel:
    """Translate Orbit AI chat contracts to OpenAI's Responses API."""

    def __init__(self, client: _OpenAIClient, info: AIModel) -> None:
        """Bind a shared client to one configured model description."""
        if info.provider != "openai":
            raise ValueError("OpenAIResponsesModel requires provider='openai'.")
        self._client = client
        self._info = info

    @property
    def info(self) -> AIModel:
        """Return the configured model metadata."""
        return self._info

    async def chat(self, request: ChatRequest) -> ChatResponse:
        """Generate a response and normalize provider usage, tools, and errors."""
        self._validate_request(request)
        try:
            response = await self._client.responses.create(**self._request_payload(request))
            return self._normalize_response(response, request.model_id)
        except AIError:
            raise
        except Exception as exc:
            raise self._translate_error(exc) from None

    async def stream(self, request: ChatRequest) -> AsyncIterator[ChatStreamEvent]:
        """Yield ordered text and final events, closing the provider stream on exit."""
        self._validate_request(request)
        if ModelCapability.STREAMING not in self._info.capabilities:
            raise AIError(
                AIErrorInfo(
                    code=AIErrorCode.INVALID_REQUEST,
                    message="The configured OpenAI model does not support streaming.",
                )
            )
        stream: Any = None
        sequence = 0
        response_id: str | None = None
        failed = False
        try:
            stream = await self._client.responses.create(
                **self._request_payload(request), stream=True
            )
            async for event in stream:
                event_type = getattr(event, "type", "")
                if event_type == "response.created":
                    response_id = getattr(getattr(event, "response", None), "id", None)
                elif event_type == "response.output_text.delta":
                    event_response_id = getattr(event, "response_id", None)
                    response_id = event_response_id or response_id
                    if response_id is None:
                        raise self._invalid_response()
                    delta = getattr(event, "delta", "")
                    if delta:
                        yield ChatStreamEvent(
                            response_id=response_id,
                            model_id=self._info.model_id,
                            sequence=sequence,
                            text_delta=delta,
                        )
                        sequence += 1
                elif event_type in {"response.completed", "response.incomplete"}:
                    response = getattr(event, "response", None)
                    response_id = getattr(response, "id", None) or response_id
                    if response_id is None:
                        raise self._invalid_response()
                    yield ChatStreamEvent(
                        response_id=response_id,
                        model_id=self._info.model_id,
                        sequence=sequence,
                        finish_reason=self._finish_reason(
                            response,
                            tool_calls=any(
                                getattr(item, "type", None) == "function_call"
                                for item in getattr(response, "output", ())
                            ),
                        ),
                    )
                elif event_type in {"response.failed", "error"}:
                    raise self._translate_error(getattr(event, "error", event))
        except AIError:
            failed = True
            raise
        except Exception as exc:
            failed = True
            raise self._translate_error(exc) from None
        except BaseException:
            failed = True
            raise
        finally:
            close = getattr(stream, "close", None)
            if close is not None:
                try:
                    await close()
                except Exception as exc:
                    if not failed:
                        raise self._translate_error(exc) from None

    def _validate_request(self, request: ChatRequest) -> None:
        if request.model_id != self._info.model_id:
            raise AIError(
                AIErrorInfo(
                    code=AIErrorCode.INVALID_REQUEST,
                    message="The request model does not match this OpenAI adapter.",
                )
            )
        if ModelCapability.CHAT not in self._info.capabilities:
            raise AIError(
                AIErrorInfo(
                    code=AIErrorCode.INVALID_REQUEST,
                    message="The configured OpenAI model does not support chat.",
                )
            )
        if request.tools and ModelCapability.TOOL_CALLING not in self._info.capabilities:
            raise AIError(
                AIErrorInfo(
                    code=AIErrorCode.INVALID_REQUEST,
                    message="The configured OpenAI model does not support tool calling.",
                )
            )
        if (
            request.response_format is ResponseFormat.JSON
            and ModelCapability.STRUCTURED_OUTPUT not in self._info.capabilities
        ):
            raise AIError(
                AIErrorInfo(
                    code=AIErrorCode.INVALID_REQUEST,
                    message="The configured OpenAI model does not support JSON output.",
                )
            )

    def _request_payload(self, request: ChatRequest) -> dict[str, object]:
        input_items: list[dict[str, object]] = []
        for message in request.messages:
            if message.role is MessageRole.TOOL:
                input_items.append(
                    {
                        "type": "function_call_output",
                        "call_id": message.tool_call_id,
                        "output": message.content,
                    }
                )
                continue
            if message.content:
                input_items.append({"role": message.role.value, "content": message.content})
            for tool_call in message.tool_calls:
                input_items.append(
                    {
                        "type": "function_call",
                        "call_id": tool_call.call_id,
                        "name": tool_call.name,
                        "arguments": json.dumps(tool_call.arguments, separators=(",", ":")),
                    }
                )

        payload: dict[str, object] = {"model": request.model_id, "input": input_items}
        options = request.options
        if options.temperature is not None:
            payload["temperature"] = options.temperature
        if options.top_p is not None:
            payload["top_p"] = options.top_p
        if options.max_output_tokens is not None:
            payload["max_output_tokens"] = options.max_output_tokens
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.input_schema,
                }
                for tool in request.tools
            ]
            payload["tool_choice"] = request.tool_choice.value
        if request.response_format is ResponseFormat.JSON:
            payload["text"] = {"format": {"type": "json_object"}}
        return payload

    def _normalize_response(self, response: Any, requested_model: str) -> ChatResponse:
        response_id = getattr(response, "id", None)
        if not isinstance(response_id, str) or not response_id:
            raise self._invalid_response()
        if getattr(response, "status", "completed") == "failed":
            raise AIError(
                AIErrorInfo(
                    code=AIErrorCode.UNAVAILABLE,
                    message="OpenAI could not complete the model request.",
                    retryable=True,
                )
            )
        content = getattr(response, "output_text", "") or ""
        calls: list[AIToolCall] = []
        for item in getattr(response, "output", ()):
            if getattr(item, "type", None) != "function_call":
                continue
            try:
                arguments = json.loads(item.arguments)
            except (AttributeError, json.JSONDecodeError):
                raise self._invalid_response() from None
            if not isinstance(arguments, dict):
                raise self._invalid_response()
            calls.append(AIToolCall(call_id=item.call_id, name=item.name, arguments=arguments))
        if not content and not calls:
            raise self._invalid_response()

        usage_object = getattr(response, "usage", None)
        usage = None
        if usage_object is not None:
            input_tokens = usage_object.input_tokens
            output_tokens = usage_object.output_tokens
            usage = TokenUsage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=input_tokens + output_tokens,
            )
        created = getattr(response, "created_at", None)
        created_at = datetime.fromtimestamp(created, tz=UTC) if isinstance(created, int) else None
        return ChatResponse(
            response_id=response_id,
            model_id=getattr(response, "model", requested_model),
            message=AIMessage(role=MessageRole.ASSISTANT, content=content, tool_calls=tuple(calls)),
            finish_reason=self._finish_reason(response, tool_calls=bool(calls)),
            usage=usage,
            created_at=created_at,
        )

    @staticmethod
    def _finish_reason(response: Any, *, tool_calls: bool = False) -> FinishReason:
        if tool_calls:
            return FinishReason.TOOL_CALL
        status = getattr(response, "status", "completed")
        if status == "completed":
            return FinishReason.STOP
        reason = getattr(getattr(response, "incomplete_details", None), "reason", None)
        if reason == "max_output_tokens":
            return FinishReason.LENGTH
        if reason == "content_filter":
            return FinishReason.CONTENT_FILTER
        return FinishReason.OTHER

    @staticmethod
    def _invalid_response() -> AIError:
        return AIError(
            AIErrorInfo(
                code=AIErrorCode.RESPONSE_INVALID,
                message="OpenAI returned a response that does not match the Orbit AI contract.",
            )
        )

    @staticmethod
    def _translate_error(error: object) -> AIError:
        """Map provider failures by status without retaining raw response text."""
        status = getattr(error, "status_code", None)
        error_name = type(error).__name__.lower()
        if status == 401:
            code, message, retryable = (
                AIErrorCode.AUTHENTICATION,
                "OpenAI rejected the configured credentials.",
                False,
            )
        elif status == 403:
            code, message, retryable = (
                AIErrorCode.PERMISSION,
                "OpenAI denied this model request.",
                False,
            )
        elif status == 429:
            code, message, retryable = (
                AIErrorCode.RATE_LIMITED,
                "OpenAI is rate limiting requests.",
                True,
            )
        elif status == 408 or "timeout" in error_name:
            code, message, retryable = (
                AIErrorCode.TIMEOUT,
                "The OpenAI request timed out.",
                True,
            )
        elif isinstance(status, int) and status >= 500:
            code, message, retryable = (
                AIErrorCode.UNAVAILABLE,
                "OpenAI is temporarily unavailable.",
                True,
            )
        elif isinstance(status, int) and status >= 400:
            code, message, retryable = (
                AIErrorCode.INVALID_REQUEST,
                "OpenAI rejected the request.",
                False,
            )
        else:
            code, message, retryable = (
                AIErrorCode.UNAVAILABLE,
                "The OpenAI request could not be completed.",
                True,
            )
        return AIError(AIErrorInfo(code=code, message=message, retryable=retryable))
