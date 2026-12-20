# Changelog

All notable changes are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.1.1] - 2026-12-20

Patch release: one web UI fix and two release-pipeline updates. No API, configuration, database or
storage-format changes.

### Fixed
- Web UI: an older, slower list response could overwrite a newer one and show a stale file list; only the latest request now renders.

### Changed
- Release workflow uses `docker/setup-buildx-action` v4 and `docker/metadata-action` v6.

## [1.1.0] - 2026-12-20

FileVault gains a web interface, a zero-cost way to run it on your own machine, and a browser-only
demo on GitHub Pages. No API, configuration or storage-format breaking changes; database migration
`0002` adds two indexes (run `filevault migrate`).

### Added
- `docs/project-setup.md` (repository settings checklist, auto-deleting merged branches) and a reusable `browser-demo` skill under `.claude/skills/`.
- Browser-only demo of the web UI on GitHub Pages (`/demo/`): the unmodified UI plus `demo/demo-api.js`, an in-browser API on IndexedDB and WebCrypto. Built by `scripts/build_demo.py` in the docs workflow and tested end to end in CI (`tests/e2e/run-demo.sh`).
- Bundled web UI at `/ui/` (sign in, folders, drag-and-drop upload with progress, download, versions, rename/move, trash, share links, quota) and a public share page; no build step and no third-party assets. Disable with `FILEVAULT_UI_ENABLED=false`.
- `docker-compose.local.yml` and `scripts/setup-local.sh`: a zero-cost, single-container SQLite deployment for your own machine.
- Browser end-to-end test (`tests/e2e`, run in CI).
- `filevault prune` and `FILEVAULT_AUDIT_RETENTION_DAYS` to bound refresh-token and audit tables.
- `FILEVAULT_DATABASE_POOL_SIZE` / `FILEVAULT_DATABASE_MAX_OVERFLOW`.
- Composite index for file listings and an index on refresh-token expiry (migration `0002`).
- `uv.lock` and a hash-pinned `requirements.txt`; CI verifies they are current and audits them.

### Changed
- The Docs workflow also runs when `.github/workflows/docs.yml` itself changes, so action bumps in the Pages deploy path are tested before they land on `main`.
- Share links created in the UI are now relative to the current page instead of `location.origin/ui/…`.
- The UI is served with its own strict Content-Security-Policy (same-origin scripts/styles only); the API keeps `default-src 'none'`.
- Production compose no longer mounts `/tmp` as RAM-backed tmpfs (large uploads are spooled there); it uses a volume.
- Request middleware is now pure ASGI (no buffering of streamed downloads).
- Failed uploads remove the stored blob; concurrent version uploads return `409 conflict`.
- Docker image installs dependencies with `--require-hashes`.

## [1.0.0] - 2026-12-19

### Added
- Encrypted file storage API: upload, download, rename/move, folders, search, pagination.
- Envelope encryption (per-version AES-256-GCM data keys, chunked streaming format, wrapped by rotatable master keys) and `filevault rotate-keys`.
- File versioning with automatic pruning, trash/restore/purge and retention-based cleanup.
- Share links with expiry, password, download limits and revocation.
- Accounts with Argon2id hashing, JWT access tokens, rotating single-use refresh tokens with reuse detection, quotas, admin API and audit log.
- Local filesystem and S3-compatible storage backends.
- `filevault` CLI (serve, migrate, create-admin, generate keys, verify, purge-trash, export-openapi).
- Health/readiness endpoints, Prometheus metrics, structured JSON logging, security headers, rate limiting.
- Alembic migrations, Dockerfile (non-root), docker-compose with PostgreSQL.
- CI (lint, types, tests on Python 3.11–3.13, PostgreSQL migration check, dependency audit, image build), release automation, documentation site.
