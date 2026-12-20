# FileVault

Self-hosted, encrypted file storage with versioning, sharing and quotas.

* **Encrypted at rest** — per-file AES-256-GCM keys wrapped by rotatable master keys.
* **Versioned** — keep and download previous versions, with automatic pruning.
* **Sharing** — expiring, password-protected, download-limited public links.
* **Multi-user** — quotas, admin controls, audit log, refresh-token rotation.
* **Pluggable storage** — local disk or S3-compatible object storage.
* **Operable** — health/readiness probes, Prometheus metrics, structured logs, migrations, CLI.

Start with [Getting started](getting-started.md), or try the [browser-only demo](browser-demo.md) (no install, no server).
