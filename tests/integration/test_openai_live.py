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
"""Opt-in checks against the configured OpenAI Responses API model."""

from __future__ import annotations

import os

import pytest
from orbit_ai import AIMessage, AIModel, ChatRequest, MessageRole, ModelCapability
from pydantic import SecretStr

from orbit_ai_providers import OpenAIConfig, OpenAIProvider


def _provider() -> tuple[OpenAIProvider, AIModel]:
    api_key = os.environ.get("ORBIT_OPENAI_API_KEY")
    model_id = os.environ.get("ORBIT_OPENAI_MODEL")
    if not api_key or not model_id:
        pytest.skip("Set ORBIT_OPENAI_API_KEY and ORBIT_OPENAI_MODEL for live API checks.")

    model = AIModel(
        provider="openai",
        model_id=model_id,
        display_name="Configured live integration model",
        context_window=128_000,
        capabilities=frozenset({ModelCapability.CHAT, ModelCapability.STREAMING}),
    )
    return OpenAIProvider(OpenAIConfig(api_key=SecretStr(api_key)), [model]), model


@pytest.mark.live
@pytest.mark.asyncio
async def test_live_openai_chat_returns_a_normalized_response() -> None:
    provider, model = _provider()
    request = ChatRequest(
        model_id=model.model_id,
        messages=(AIMessage(role=MessageRole.USER, content="Reply with one short greeting."),),
    )

    try:
        response = await provider.get_model(model.model_id).chat(request)
    finally:
        await provider.aclose()

    assert response.response_id
    assert response.model_id == model.model_id
    assert response.message.role is MessageRole.ASSISTANT
    assert response.message.content.strip()


@pytest.mark.live
@pytest.mark.asyncio
async def test_live_openai_stream_returns_ordered_text_and_completion() -> None:
    provider, model = _provider()
    request = ChatRequest(
        model_id=model.model_id,
        messages=(AIMessage(role=MessageRole.USER, content="Reply with one short greeting."),),
    )

    try:
        events = [event async for event in provider.get_model(model.model_id).stream(request)]
    finally:
        await provider.aclose()

    assert events
    assert [event.sequence for event in events] == list(range(len(events)))
    assert all(event.response_id == events[0].response_id for event in events)
    assert any(event.text_delta for event in events)
    assert events[-1].finish_reason is not None
