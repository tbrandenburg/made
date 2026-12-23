# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [v0.2.8] - 2026-12-23

### Added
- Add Microsoft 365 Copilot models to the shared model catalog used by `/api/models` and lite chat.

### Security
- Update axios and parse5 to patched releases (GHSA-6746-99mh-37fc, GHSA-wp8c-jm64-5g84).

## [v0.2.7] - 2026-12-21

### Changed
- `make release` now requires a clean checkout at `origin/main` and also bumps `package-lock.json`.
- QA and the pre-push hook only check formatting (`make format-check`); `make format` fixes it. The hook skips delete-only pushes.

### Fixed
- Stabilise the build task security test by raising its subprocess timeout.

## [v0.2.6] - 2026-12-21

### Added
- Add manual localhost web previews for repositories.

### Changed
- Improve GHAR OpenCode runtime compatibility and failure reporting.
- Improve agent command failure diagnostics.

### Fixed
- Update Vite to a patched release.

## [v0.2.5] - 2026-11-29

### Changed
- Made no longer detects whether an agent is busy. The in-memory lock, PID registry and PID-liveness guessing are removed, and overlapping messages go straight to the agent CLI instead of failing with "Agent is still processing a previous message". With OpenCode 2 the message is held until the current step ends.
- The Docker image now installs OpenCode 2 (`OPENCODE_VERSION`, default 2.4.1) and a fresh data volume defaults to the `opencode-v2` adapter. Existing volumes keep their settings; switch the adapter to `opencode-v2` in Settings.
- The agent status endpoints now report only runs started by this backend.

### Added
- Send a message while the agent is working: with an empty input the button is Cancel, once you type it becomes Send and the message is pushed to the running session. A brand-new chat without a session id keeps Cancel only.

### Fixed
- Stabilise the system test runner cleanup test under load.

## [v0.2.4] - 2026-11-25

### Security
- Update TypeScript-ESLint beyond the affected range and force patched minimatch where compatible.
- Remove unused npm-run-all2 dependency.
- Stryker 9.6.1 still pins vulnerable minimatch 10.2.6; npm currently reports no available fix for that development-only dependency.

### Added
- Initial changelog setup

## [v0.2.2] - 2026-11-22

### Fixed
- Recover OpenCode v2 history when its local service is unavailable.

## [v0.2.1] - 2026-11-21

### Added
- Add GPT-6.2 Astra and Sol model options for GitHub Copilot and OpenAI

## [v0.1.0] - 2026-03-28

### Added
- Initial stable release
- FastAPI backend with comprehensive API
- React frontend with modern UI components  
- Full CI/CD pipeline with quality gates
- Docker containerization support
- Comprehensive test suite (unit, integration, E2E)
- Security vulnerability management
- Git tagging and release automation

### Infrastructure
- GitHub Actions workflows for testing and deployment
- Makefile automation for development tasks
- Python backend with uv dependency management
- Node.js frontend with npm workspaces
- Playwright E2E testing framework

[Unreleased]: https://github.com/tbrandenburg/made/compare/v0.2.4...HEAD
[v0.2.4]: https://github.com/tbrandenburg/made/releases/tag/v0.2.4
[v0.1.0]: https://github.com/tbrandenburg/made/releases/tag/v0.1.0
