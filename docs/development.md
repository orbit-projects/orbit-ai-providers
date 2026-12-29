# Development and release checks

`orbit-ai-providers` implements replaceable adapters for the provider-neutral contracts in
[`orbit-ai`](https://github.com/orbit-projects/orbit-ai). Provider SDKs, credentials, wire mappings,
and error translation belong here; shared model contracts and tool authorization do not.

## Local setup

The package supports CPython 3.11 through 3.14. Use an environment with the Orbit AI contracts
available, then install this package's development tools:

```bash
python -m pip install -e '.[dev]'
```

Install the provider extra only when a check needs the official SDK:

```bash
python -m pip install -e '.[openai]'
```

Run the repository's quality checks from its root:

```bash
python -m pytest -q
python -m ruff check src tests
python -m ruff format --check src tests
python -m mypy
python -m build
pip-audit --skip-editable --progress-spinner off
```

Default tests use fake async SDK clients and deterministic model descriptions. Keep API calls,
credentials, private prompts, model downloads, and paid services opt-in. A fake transport does not
prove live provider compatibility.

The live OpenAI integration checks are separate from the default suite. Run them only with an API
key and a model enabled for the account:

```bash
export ORBIT_OPENAI_API_KEY='…'
export ORBIT_OPENAI_MODEL='your-enabled-model-id'
python -m pytest -q -m live tests/integration/test_openai_live.py
```

These checks send real chat and streaming requests and may incur provider charges. They are skipped
when either variable is missing. Hosted CI does not receive these credentials and does not establish
live OpenAI compatibility.

## Adapter changes

- Keep vendor SDK objects inside their adapter and expose only normalized `orbit-ai` contracts.
- Declare provider dependencies as optional extras. Keep the base install free of vendor SDKs.
- Preserve configured model identifiers and explicit capability declarations; do not silently
  advertise unsupported features.
- Keep SDK retries disabled unless a reviewed API and idempotency policy says otherwise. Retry
  ownership belongs to the application or workflow layer.
- Test request mapping, tool calls, JSON mode, streaming order and cleanup, cancellation, malformed
  provider responses, and sanitized error categories with deterministic clients.
- Never include API keys, prompts, response content, or raw provider exception text in logs or
  public errors. Treat model output and tool arguments as untrusted input.
- Record public behavior changes in the changelog and review contract compatibility against
  `orbit-ai` and downstream consumers.

## Release readiness

This repository is in pre-alpha development. CI validates the source checkout on CPython 3.11–3.14,
builds the package, and audits installed dependencies. It does not install the built artifact,
publish a package, or establish live OpenAI API compatibility.

Before a release:

- Review the version and dated changelog entry, Python support, `orbit-ai` and Pydantic bounds,
  optional SDK extra, Apache-2.0 metadata, and wheel/source contents.
- Require the hosted Python 3.11–3.14 matrix on the exact release commit, including fake-client
  contract tests, lint/format checks, strict typing, package build, and dependency audit.
- Install the built wheel and source distribution in clean environments. Verify the base package
  does not install OpenAI's SDK, and the `openai` extra does; inspect public modules and `py.typed`.
- Review OpenAI SDK/version compatibility, Responses API mappings, timeout and lifecycle behavior,
  disabled SDK retries, streaming cancellation cleanup, capability declarations, and provider-error
  redaction. Confirm `orbit-ai` compatibility and migration notes for changed public behavior.
- Keep live API validation opt-in. Before claiming compatibility with a provider API release, record
  the SDK and API versions exercised without exposing credentials or prompt data.
- Verify package ownership, release permissions, and protected publishing controls. Use provenance
  and short-lived credentials where supported.

Until artifact installation and publishing controls are verified, do not publish from a local
checkout or present pre-alpha provider support as verified live compatibility.
