# Architecture

## Ownership

`orbit-ai` defines Pydantic request, response, tool, model, streaming, and error contracts. This
package translates those contracts to provider SDKs and wire APIs. It owns provider credentials,
transport setup, provider-specific capability declarations, response normalization, and error
translation. It does not own application workflows, agent policy, prompt composition, or tool
authorization.

```text
application or workflow
       │ shared orbit-ai contracts
       ▼
provider adapter ── provider SDK / API
       │
       └── normalized response or sanitized AIError
```

Provider implementations must remain replaceable. Vendor response types must not escape an adapter
boundary. Provider-specific features may be exposed only when their capability is declared and the
portable contract has a defined representation.

## OpenAI adapter

The first implementation uses the OpenAI Responses API through the official asynchronous Python
SDK. The adapter maps chat requests, function tools, JSON mode, usage, and text stream deltas. It
does not implement provider-managed agent loops or expose raw SDK objects. The SDK retry count is
zero by default so retries remain under explicit application or workflow ownership.

`OpenAIConfig` validates the API key, optional base URL, and bounded timeout. A provider created
with an injected SDK client does not close that caller-owned client. A provider that creates its own
client owns its asynchronous shutdown and must be closed during application cleanup.

## Errors and sensitive data

Provider exceptions and raw messages can contain credentials, request content, account identifiers,
or vendor response fragments. The adapter maps status and exception categories to `AIErrorInfo`
with fixed, bounded messages, then drops the provider exception chain. Logs and tests must not
capture prompt content, response bodies, API keys, or raw error strings.

Provider output, function-call names, arguments, and structured content are untrusted input. A
normalized tool call is only a request from the model; authorization and execution remain owned by
the application or `orbit-ai-agents`.

## Testing

Default tests use fake async SDK clients and deterministic model descriptions. They cover request
mapping, response normalization, tool calls, streaming cleanup, and error sanitization. Live API
tests require an explicit marker, credentials, and a documented reason; they must never run as part
of the ordinary package test command.

## Adding providers

Each vendor adapter gets an explicit optional dependency extra. Keep the base package free of
vendor SDKs. Document provider-specific capability limits and API behavior, keep model identifiers
application-configured rather than hard-coded, and map provider failures without exposing raw
messages. Confirm current vendor documentation before implementing or changing an API mapping.
