# FileVault

[![CI](https://github.com/Prabhath003/FileVault/actions/workflows/ci.yml/badge.svg)](https://github.com/Prabhath003/FileVault/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)

Self-hosted, **encrypted file storage** with versioning, sharing links and per-user quotas —
a single FastAPI service backed by SQLite/PostgreSQL and local disk or S3.

## Features

- **Envelope encryption** — every file version gets its own AES-256-GCM key (chunked, tamper- and truncation-evident); keys are wrapped by rotatable master keys. Storage backends only ever see ciphertext.
- **Versioning & trash** — keep history (configurable cap), restore from trash, automatic expiry.
- **Share links** — expiring, optional password, download limits, instant revocation; tokens stored only as hashes.
- **Accounts** — Argon2id passwords, short-lived JWT access tokens, single-use rotating refresh tokens with reuse detection, per-user quotas, admin API and audit log.
- **Web UI included** — sign in, browse folders, drag-and-drop upload, versions, trash and share links; no build step, no third-party assets.
- **Live demo** — [try the UI in your browser](https://prabhath003.github.io/FileVault/demo/); runs entirely client-side on GitHub Pages ([how](docs/browser-demo.md)).
- **Free to run** — one Docker container with SQLite on your own machine; no cloud account needed ([guide](docs/local-setup.md)).
- **Pluggable storage** — local filesystem or S3-compatible object store.
- **Production ready** — health/readiness probes, Prometheus metrics, JSON logs with request IDs, security headers, rate limiting, Alembic migrations, non-root hardened container.
- **Typed & tested** — `mypy --strict`, ruff, ≥ 90 % test coverage enforced in CI.

## Quick start

**On your own computer, free (Docker + SQLite):**

```bash
git clone https://github.com/Prabhath003/FileVault && cd FileVault
./scripts/setup-local.sh && docker compose -f docker-compose.local.yml up -d --build
# open http://localhost:8000 and create the first (admin) account
```

**Production-style with PostgreSQL:**

```bash
git clone https://github.com/Prabhath003/FileVault && cd FileVault
cp .env.example .env     # then fill in FILEVAULT_SECRET_KEY, FILEVAULT_MASTER_KEYS, POSTGRES_PASSWORD
docker compose up -d
curl localhost:8000/readyz
```

Without Docker:

```bash
pip install 'filevault[all]'
export FILEVAULT_SECRET_KEY=$(filevault generate-secret)
export FILEVAULT_MASTER_KEYS=$(filevault generate-key k1)
filevault migrate && filevault serve
```

The first account you register becomes the administrator. Interactive API docs are served at `/docs`.

> ⚠️ **Back up `FILEVAULT_MASTER_KEYS`.** Without them, stored files cannot be decrypted.

## Documentation

| | |
|---|---|
| [Run it free locally](docs/local-setup.md) | Docker + SQLite on your own machine, backups |
| [Web UI](docs/web-ui.md) | What the interface does, security notes |
| [Browser-only demo](docs/browser-demo.md) | Try it with no server; how it works and its limits |
| [Getting started](docs/getting-started.md) | Install, first upload, CLI |
| [Configuration](docs/configuration.md) | Every setting |
| [API reference](docs/api.md) | Endpoints and error format |
| [Architecture](docs/architecture.md) | Design, encryption format, limits |
| [Security](docs/security.md) | Threat model and hardening checklist |
| [Operations](docs/operations.md) | Proxy, backups, upgrades, monitoring |
| [Development](docs/development.md) | Local setup, CI/CD, releasing |
| [Project setup playbook](docs/project-setup.md) | Repo settings (auto-delete branches, protection), reusable demo skill |

## Development

```bash
make install && source .venv/bin/activate
make check    # ruff + mypy + pytest
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © Prabhath Chellingi
