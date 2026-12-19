# Changelog

All notable changes are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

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
- CI (lint, types, tests on Python 3.11–3.13, PostgreSQL migration check, dependency audit, image build), CodeQL, release automation, documentation site.
