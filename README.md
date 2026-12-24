# Orbit AI Providers

Orbit AI Providers implements replaceable model adapters against the stable contracts in
[`orbit-ai`](../orbit-ai/README.md). Its first adapter uses OpenAI's Responses API. Provider SDKs and
credentials remain isolated from the provider-neutral Core package.

## Install

Install the OpenAI integration explicitly:

```bash
python -m pip install 'orbit-ai-providers[openai]'
```

The base package does not install a vendor SDK. This keeps provider choice explicit and avoids
adding unused clients to an application's environment.

## Compatibility and upgrades

This package supports Python 3.11 through 3.14 and is pre-alpha. Its provider API may change before
1.0. Review the [changelog](CHANGELOG.md) and the adapter's capability and SDK requirements when
upgrading; the `openai` extra remains optional.

## OpenAI Responses API

```python
from pydantic import SecretStr

from orbit_ai import AIModel, ModelCapability
from orbit_ai_providers import OpenAIConfig, OpenAIProvider

model_info = AIModel(
    provider="openai",
    model_id="your-model-id",
    display_name="Configured model",
    context_window=32_000,
    capabilities=frozenset(
        {ModelCapability.CHAT, ModelCapability.STREAMING, ModelCapability.STRUCTURED_OUTPUT}
    ),
)
provider = OpenAIProvider(
    OpenAIConfig(api_key=SecretStr("read-from-your-secret-store")),
    [model_info],
)
model = provider.get_model(model_info.model_id)

# Build a ChatRequest with orbit-ai's Pydantic models and call await model.chat(request).
# Always close a provider that created its own SDK client when its application shuts down.
```

Provide credentials through the application's secret manager or environment-backed configuration.
`SecretStr` masks the key in model representations. The adapter does not log request content or raw
provider errors. It maps failures to bounded Orbit AI errors. SDK retries are disabled so retry
ownership remains visible to the application or workflow layer.

See [architecture](docs/architecture.md), [development and release checks](docs/development.md),
and [contribution guidance](CONTRIBUTING.md) before adding another provider. Each adapter must pass
the same local contract tests. Default tests must not make live API calls. The OpenAI adapter
follows the [Responses API](https://platform.openai.com/docs/api-reference/responses); confirm
current vendor documentation before changing its mapping.
