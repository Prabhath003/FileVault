# Operations

## Deployment behind a reverse proxy

Example Caddy configuration:

```text
files.example.com {
    request_body { max_size 5GB }
    reverse_proxy filevault:8000
}
```

Set `FILEVAULT_TRUSTED_PROXIES` to the proxy's address so audit logs and rate limits see real client IPs.
Uploads are streamed, so disable proxy request buffering for large files (nginx: `proxy_request_buffering off;`).

## Backups

A restorable backup consists of **three** things, taken together:

1. the database (`pg_dump`, or the SQLite file via `sqlite3 .backup`),
2. the blob store (volume snapshot or S3 versioning/replication),
3. the master keys (from your secret manager).

Database and blobs may be slightly out of step; `filevault verify` after a restore reports any version whose blob is missing.

## Upgrades

1. Back up.
2. Pull the new image / `pip install -U filevault`.
3. `filevault migrate` (the container does this automatically).
4. Check `/readyz`.

Run migrations from a single place (one job or one replica) when several replicas share a database; they are idempotent but not designed to race.

Rollback: restore the backup and previous version; migrations are not guaranteed to be reversible against live data.

## Scheduled jobs

Run from cron / a Kubernetes CronJob / a compose sidecar:

| Schedule | Command |
|---|---|
| Daily | `filevault purge-trash` and `filevault prune` |
| Weekly | `filevault verify --limit 1000` |

## Monitoring

* `/healthz` (liveness) and `/readyz` (database + storage) for orchestrators.
* `/metrics` — `filevault_http_requests_total{method,route,status}` and `filevault_http_request_seconds`.
* Logs are JSON on stdout with a `request_id` on every line.
* `/api/v1/admin/audit` records registrations, logins (and failures), uploads, versions, trash/purge, shares and admin actions.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Startup error about `FILEVAULT_MASTER_KEYS` | Key missing, not base64, or not 32 bytes |
| `integrity_failure` on download | Blob missing/corrupted, or the master key id that wrapped it was removed from config |
| `507 quota_exceeded` | User over quota; raise with `PATCH /admin/users/{id}` |
| `database is locked` | SQLite under concurrent writes; move to PostgreSQL |
