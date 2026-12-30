# Changelog

## Unreleased

- Normalize OpenAI stream cleanup failures without exposing SDK exception details or replacing
  cancellation and earlier stream errors.
- Fix links to the Orbit AI contract repository for standalone clones.
- Remove current package distribution-status wording and document the optional OpenAI extra.
- Add opt-in live OpenAI chat and streaming integration checks using the configured account model.

All notable changes to `orbit-ai-providers` are documented here.

## [0.1.0a1] - Unreleased

### Changed

- Point package metadata source, issue, and documentation links to the Orbit Projects repository.

### Added

- Removed workspace-specific installation instructions and added an async OpenAI Responses API
  quickstart.
- Established the initial repository boundary and development policy.
- Added an async OpenAI Responses API adapter with Pydantic configuration, request and response
  normalization, tool calls, streaming, and sanitized errors.
- Added local fake-client tests; default tests do not contact a model provider.
- Documented the supported Python range and pre-alpha upgrade guidance.
