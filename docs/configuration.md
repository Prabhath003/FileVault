# Configuration

FileVault is configured entirely through environment variables prefixed with `FILEVAULT_`.
A `.env` file in the working directory is also read. See [`.env.example`](https://github.com/Prabhath003/FileVault/blob/main/.env.example).

The process **refuses to start** if the secret key or master keys are missing or malformed, so
misconfiguration is caught immediately rather than at the first upload.

## Reference

| Variable | Default | Description |
|---|---|---|
| `FILEVAULT_ENVIRONMENT` | `development` | `development`, `test` or `production`. |
| `FILEVAULT_APP_NAME` | `FileVault` | Title shown in the OpenAPI docs. |
| `FILEVAULT_LOG_LEVEL` | `INFO` | Log verbosity. |
| `FILEVAULT_LOG_JSON` | `true` | Emit JSON logs (recommended in production); `false` gives human-readable text. |
| `FILEVAULT_PUBLIC_BASE_URL` | `http://localhost:8000` | External URL, used to build share links (`<url>/s/<token>`). |
| `FILEVAULT_CORS_ORIGINS` | *(empty)* | Comma-separated allowed browser origins. Empty disables CORS. |
| `FILEVAULT_UI_ENABLED` | `true` | Serve the bundled web UI at `/ui/` (and redirect `/` to it). |
| `FILEVAULT_DOCS_ENABLED` | `true` | Serve `/docs`, `/redoc` and `/openapi.json`. Disable in production if not needed. |
| `FILEVAULT_METRICS_ENABLED` | `true` | Serve Prometheus metrics at `/metrics`. Restrict at your proxy. |
| `FILEVAULT_TRUSTED_PROXIES` | *(empty)* | Comma-separated proxy IPs (or `*`) whose `X-Forwarded-For` is trusted for client IPs. |
| `FILEVAULT_DATABASE_URL` | `sqlite:///./data/filevault.db` | SQLAlchemy URL. `sqlite:///path` or `postgresql+psycopg://user:pw@host/db`. |
| `FILEVAULT_DATABASE_ECHO` | `false` | Log all SQL (debugging only). |
| `FILEVAULT_DATABASE_POOL_SIZE` | `10` | Connection pool size (PostgreSQL). Size so `workers × (pool + overflow)` stays below the server's `max_connections`. |
| `FILEVAULT_DATABASE_MAX_OVERFLOW` | `20` | Extra connections allowed beyond the pool under burst load. |
| `FILEVAULT_SECRET_KEY` | *(none)* | **Required.** ≥ 32 characters; signs JWTs. Generate with `filevault generate-secret`. |
| `FILEVAULT_MASTER_KEYS` | *(none)* | **Required.** `id:base64key[,id:base64key…]`, each key 32 bytes. Generate with `filevault generate-key`. |
| `FILEVAULT_ACTIVE_MASTER_KEY_ID` | *(unset)* | Key used to wrap new data keys. Required when more than one master key is configured. |
| `FILEVAULT_ACCESS_TOKEN_TTL_SECONDS` | `900` | Access token lifetime. |
| `FILEVAULT_REFRESH_TOKEN_TTL_SECONDS` | `604800` | Refresh token lifetime. |
| `FILEVAULT_JWT_ALGORITHM` | `HS256` | HMAC algorithm for JWTs. |
| `FILEVAULT_ALLOW_REGISTRATION` | `true` | Allow self-service sign-up. The very first account is always allowed and becomes administrator. |
| `FILEVAULT_PASSWORD_MIN_LENGTH` | `12` | Minimum password length (also requires mixed case and a digit/symbol). |
| `FILEVAULT_AUTH_RATE_LIMIT_PER_MINUTE` | `10` | Per-IP limit on login/register/refresh/share-download attempts, per process. `0` disables. |
| `FILEVAULT_MAX_UPLOAD_BYTES` | `5368709120` | Largest accepted upload. |
| `FILEVAULT_DEFAULT_QUOTA_BYTES` | `10737418240` | Quota given to new users (all versions count). |
| `FILEVAULT_ENCRYPTION_CHUNK_BYTES` | `65536` | Plaintext bytes per authenticated encryption chunk (1 KiB – 16 MiB). |
| `FILEVAULT_TRASH_RETENTION_DAYS` | `30` | Days a trashed file is kept before `filevault purge-trash` deletes it. |
| `FILEVAULT_AUDIT_RETENTION_DAYS` | `365` | `filevault prune` deletes audit events older than this. `0` keeps them forever. |
| `FILEVAULT_MAX_VERSIONS_PER_FILE` | `20` | Older versions beyond this are deleted automatically. |
| `FILEVAULT_SHARE_MAX_TTL_SECONDS` | `2592000` | Upper bound on share-link lifetime; "never expires" is capped to this. |
| `FILEVAULT_STORAGE_BACKEND` | `local` | `local` or `s3`. |
| `FILEVAULT_STORAGE_LOCAL_PATH` | `data/blobs` | Directory for encrypted blobs (local backend). |
| `FILEVAULT_S3_BUCKET` | *(unset)* | Bucket name (required for `s3`). |
| `FILEVAULT_S3_PREFIX` | `filevault/` | Key prefix inside the bucket. |
| `FILEVAULT_S3_REGION` | *(unset)* | AWS region. |
| `FILEVAULT_S3_ENDPOINT_URL` | *(unset)* | Custom endpoint for S3-compatible stores such as MinIO. |

## Generating secrets

```bash
filevault generate-secret      # value for FILEVAULT_SECRET_KEY
filevault generate-key k1      # "k1:<base64>" entry for FILEVAULT_MASTER_KEYS
```

!!! danger "Back up your master keys"
    Master keys wrap the per-file encryption keys. **If they are lost, every stored file is
    permanently unreadable.** Keep them in a secret manager and keep an offline copy.

## Choosing a database

| Backend | When to use |
|---|---|
| SQLite (default) | Single node, small teams, evaluation. One writer at a time. |
| PostgreSQL | Production, multiple workers/instances. Install with `pip install 'filevault[postgres]'`. |

## Choosing blob storage

| Backend | Notes |
|---|---|
| `local` | Directory on a persistent volume. Simple; back it up with the database. |
| `s3` | Amazon S3 or compatible. Install `filevault[s3]`. Credentials come from the standard AWS chain (env vars, instance role, …). Only ciphertext is uploaded. |
