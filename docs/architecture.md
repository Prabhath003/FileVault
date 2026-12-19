# Architecture

```text
client ──HTTPS──▶ reverse proxy ──▶ FileVault (FastAPI)
                                      ├─ SQL database  (users, metadata, wrapped keys, audit)
                                      └─ blob storage  (ciphertext only: local disk or S3)
```

Layers in `src/filevault/`:

| Package | Responsibility |
|---|---|
| `api/` | HTTP routes, dependencies, streaming helpers |
| `services/` | Business rules (auth, files, shares, audit) — no HTTP knowledge |
| `security/` | Envelope encryption, Argon2id password hashing, JWT/share tokens |
| `storage/` | `StorageBackend` interface; local and S3 implementations |
| `models.py`, `db.py` | SQLAlchemy models and engine; Alembic migrations in `migrations/` |
| `config.py` | Validated settings from the environment |

## Upload flow

1. Request body is streamed (never fully in memory) while the plaintext SHA-256 and size are computed.
2. A fresh random 256-bit **data key** is generated for this file version.
3. Content is encrypted chunk-by-chunk to a temporary file.
4. The user's quota is reserved with an atomic `UPDATE … WHERE used + size <= quota`.
5. The ciphertext is written to the storage backend (atomic rename locally; multipart on S3).
6. The data key is **wrapped** with the active master key and stored with the version row.

Downloads reverse this and verify each chunk's authentication tag *before* releasing its plaintext.

## Encryption format

Content uses AES-256-GCM in a chunked (STREAM-style) construction:

```text
header  = "FVLT" | version(1) | chunk_size(4) | nonce_prefix(7)
chunk_i = AES-GCM(key, nonce = prefix | i(4) | last_flag(1), plaintext_i, aad = header)
```

Binding the chunk index and a final-chunk flag into the nonce means chunks cannot be reordered,
duplicated, dropped or appended without detection — including truncation exactly at a chunk
boundary. Data keys are wrapped with AES-256-GCM using the master key id as associated data.

## Key rotation

Master keys are identified by id. Add a new key to `FILEVAULT_MASTER_KEYS`, set
`FILEVAULT_ACTIVE_MASTER_KEY_ID` to it, restart, then run `filevault rotate-keys`. Only small
wrapped keys in the database are rewritten; stored files are untouched. Once
`rotate-keys` reports `re-wrapped 0`, the old key can be removed.

## Data model

`users` → `files` → `file_versions` (one wrapped key and one blob each) · `share_links` ·
`refresh_tokens` · `audit_events`.

## Engineering notes

* **Pure ASGI middleware** for request IDs, security headers, metrics and access logs, so streamed
  downloads are never buffered or wrapped by `BaseHTTPMiddleware`.
* **Constant-memory streaming** for uploads, encryption and downloads; large files cost O(chunk) RAM.
* **Atomic quota accounting** with a conditional `UPDATE`, no read-modify-write race.
* **Failure cleanup:** if metadata cannot be committed after the blob is stored, the blob is deleted and
  the quota reservation rolls back with the transaction. Concurrent version uploads yield `409`.
* **Indexes** match the hot queries (`owner, deleted_at, name` for listings; token expiry for pruning).
* **Bounded tables:** `filevault prune` removes expired refresh tokens and old audit events. Revoked but
  unexpired refresh tokens are kept on purpose so token replay can be detected.
* **Reproducible builds:** `uv.lock` pins everything; the image installs from a hash-pinned
  `requirements.txt` (`pip --require-hashes`), audited with `pip-audit` in CI.
* Low-cardinality metrics: labels use route *templates*, never raw URLs or IDs.

## Known limits

* The rate limiter is in-process; with several replicas the effective limit is per replica. Add
  limits at your proxy for strict global enforcement.
* SQLite supports a single writer; use PostgreSQL for concurrent deployments.
* Quota accounting and blob writes are not one transaction. A crash between them can leave an
  orphaned blob; it is harmless (encrypted, unreferenced) and not counted against quota.
* Downloads do not support HTTP `Range` requests yet (chunked encryption makes it possible; not implemented).
* The file list loads each file's versions (capped by `FILEVAULT_MAX_VERSIONS_PER_FILE`); very large pages with many versions cost more.
* Share downloads count when they start, not when they finish.
* File names, sizes and folder structure are stored unencrypted in the database.
