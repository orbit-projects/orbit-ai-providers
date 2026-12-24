# Orbit AI Providers

Orbit AI Providers implements replaceable model adapters against the stable contracts in
[`orbit-ai`](../orbit-ai/README.md). Its first adapter uses OpenAI's Responses API. Provider SDKs and
credentials remain isolated from the provider-neutral Core package.

## Install

The package has not been published to PyPI. From the Orbit workspace root, install the local
contracts and the OpenAI integration explicitly:

```bash
python -m pip install -e ./orbit-ai -e './orbit-ai-providers[openai]'
```

The base package does not install a vendor SDK. This keeps provider choice explicit and avoids
adding unused clients to an application's environment.

## Compatibility and upgrades

This package supports Python 3.11 through 3.14 and is pre-alpha. Its provider API may change before
1.0. Review the [changelog](CHANGELOG.md) and the adapter's capability and SDK requirements when
upgrading; the `openai` extra remains optional.

## OpenAI Responses API

```python
import asyncio
import os

from pydantic import SecretStr

from orbit_ai import AIMessage, AIModel, ChatRequest, MessageRole, ModelCapability
from orbit_ai_providers import OpenAIConfig, OpenAIProvider

async def main() -> None:
    model_info = AIModel(
        provider="openai",
        model_id="your-enabled-model-id",
        display_name="Configured model",
        context_window=32_000,
        capabilities=frozenset({ModelCapability.CHAT}),
    )
    provider = OpenAIProvider(
        OpenAIConfig(api_key=SecretStr(os.environ["OPENAI_API_KEY"])),
        [model_info],
    )
    try:
        request = ChatRequest(
            model_id=model_info.model_id,
            messages=(AIMessage(role=MessageRole.USER, content="Give a one-sentence greeting."),),
        )
        response = await provider.get_model(model_info.model_id).chat(request)
        print(response.message.content)
    finally:
        await provider.aclose()


asyncio.run(main())
```

Set `OPENAI_API_KEY` through the application's secret manager or environment. Replace
`your-enabled-model-id` with a model available to your account. `SecretStr` masks the key in model
representations. The adapter does not log request content or raw provider errors. It maps failures
to bounded Orbit AI errors. SDK retries are disabled so retry ownership remains visible to the
application or workflow layer. The sample sends a live request when run and is not part of the
default test suite. Always close a provider that created its own SDK client when the application
shuts down.

See [architecture](docs/architecture.md), [development and release checks](docs/development.md),
and [contribution guidance](CONTRIBUTING.md) before adding another provider. Each adapter must pass
the same local contract tests. Default tests must not make live API calls. The OpenAI adapter
follows the [Responses API](https://platform.openai.com/docs/api-reference/responses); confirm
current vendor documentation before changing its mapping.
