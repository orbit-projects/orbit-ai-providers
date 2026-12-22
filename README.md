# Orbit AI Providers

Replaceable AI model provider adapters for Orbit AI.

## Scope

Implement provider adapters against orbit-ai contracts. Isolate SDKs, credentials, network behavior, retry policy, and provider error translation in this repository.

## Architecture

See [the architecture guide](docs/architecture.md) for ownership, contracts, security boundaries, and planned integration points. This package follows Orbit's plugin-first design: contracts stay provider-neutral, optional implementations remain replaceable, and provider credentials are never embedded in source or examples.

## Status

This repository is in pre-alpha development. The README and architecture guide define the intended boundary; they do not claim that every listed capability is implemented. Release notes and tests identify the behavior that is available in each version.

## Installation

The package is published independently and targets Python 3.11 through 3.14. Installation instructions will be finalized with the first published pre-release. Until then, use an editable checkout in a local Orbit workspace.

## Development

Read [CONTRIBUTING.md](CONTRIBUTING.md) before making changes. Use deterministic local tests by default. Provider calls, model downloads, paid APIs, and external services must remain opt-in.

## Security and license

Report vulnerabilities using [SECURITY.md](SECURITY.md). This project is licensed under Apache-2.0; see [LICENSE](LICENSE).
