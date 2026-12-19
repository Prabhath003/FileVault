# API reference

Base path: `/api/v1`. All responses are JSON except file downloads. The authoritative, always
up-to-date schema is the OpenAPI document (`/openapi.json`, or `filevault export-openapi`).

Authenticated endpoints need `Authorization: Bearer <access_token>`.

## Errors

Every error has the same shape:

```json
{"error": {"code": "not_found", "message": "file not found", "details": {}, "request_id": "9f1c…"}}
```

| HTTP | `code` | Meaning |
|---|---|---|
| 401 | `unauthenticated` | Missing/invalid/expired token or bad credentials |
| 403 | `forbidden` | Not allowed (e.g. non-admin, registration disabled) |
| 404 | `not_found` | Missing, or not yours (existence is not leaked) |
| 409 | `conflict` | e.g. email already registered |
| 410 | `gone` | Share link expired, revoked or exhausted |
| 413 | `payload_too_large` | Over `FILEVAULT_MAX_UPLOAD_BYTES` |
| 422 | `validation_error` | Invalid input |
| 429 | `rate_limited` | See `Retry-After` header |
| 500 | `integrity_failure` | Stored data unreadable or fails verification |
| 507 | `quota_exceeded` | Storage quota exhausted |

Send `X-Request-ID` to correlate with server logs; one is generated if absent and echoed back.

## Auth

| Method & path | Description |
|---|---|
| `POST /auth/register` | Create account (`{email, password}`). First account is admin. |
| `POST /auth/login` | Returns `{access_token, refresh_token, expires_in}` |
| `POST /auth/refresh` | Rotate refresh token. **Single use**; replaying one revokes the whole session family. |
| `POST /auth/logout` | Revoke the refresh-token family |
| `GET /auth/me` | Current user, quota and usage |
| `POST /auth/change-password` | Also signs out all sessions |

## Files

| Method & path | Description |
|---|---|
| `POST /files` | Multipart upload: `file`, optional `folder` (default `/`), `name` |
| `GET /files` | List. Query: `folder`, `q` (name contains), `trashed`, `limit` (≤200), `offset` |
| `GET /files/folders?folder=/` | Immediate subfolders |
| `GET /files/{id}` | Metadata |
| `PATCH /files/{id}` | Rename / move: `{name?, folder?}` |
| `GET /files/{id}/content?version=N` | Download (decrypted, integrity-verified while streaming) |
| `PUT /files/{id}/content` | Upload a new version (multipart `file`) |
| `GET /files/{id}/versions` | Version history |
| `POST /files/{id}/trash` · `POST /files/{id}/restore` | Soft delete / restore |
| `DELETE /files/{id}` | Permanently delete the file and all versions |

## Shares

| Method & path | Description |
|---|---|
| `POST /files/{id}/shares` | `{expires_in_seconds?, max_downloads?, password?}` → returns `token` and `url` **once** |
| `GET /files/{id}/shares` | List your shares for a file (tokens are never shown again) |
| `DELETE /shares/{share_id}` | Revoke |
| `GET /public/{token}` | Unauthenticated metadata |
| `GET /public/{token}/content` · `GET /s/{token}` | Unauthenticated download; password in `X-Share-Password` header |

## Admin (administrators only)

| Method & path | Description |
|---|---|
| `GET /admin/users` · `PATCH /admin/users/{id}` | List; set `is_active`, `is_admin`, `quota_bytes` |
| `GET /admin/audit` | Audit log; filter by `action`, `user_id` |
| `GET /admin/stats` | Totals |

## Operations endpoints (no prefix)

| Path | Description |
|---|---|
| `/healthz` | Liveness |
| `/readyz` | Readiness; `503` if database or storage is unreachable |
| `/metrics` | Prometheus metrics |
