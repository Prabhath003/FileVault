# Getting started

## Run with Docker Compose (recommended)

```bash
git clone https://github.com/Prabhath003/FileVault && cd FileVault
cp .env.example .env
```

Fill in `.env`:

```bash
docker run --rm ghcr.io/prabhath003/filevault filevault generate-secret   # FILEVAULT_SECRET_KEY
docker run --rm ghcr.io/prabhath003/filevault filevault generate-key k1    # FILEVAULT_MASTER_KEYS
```

```bash
docker compose up -d
curl localhost:8000/readyz
```

The container applies database migrations on start.

## Install with pip

```bash
pip install 'filevault[all]'
export FILEVAULT_SECRET_KEY=$(filevault generate-secret)
export FILEVAULT_MASTER_KEYS=$(filevault generate-key k1)
filevault migrate
filevault serve --host 127.0.0.1 --port 8000
```

## First steps

The **first account registered becomes the administrator**.

```bash
B=http://localhost:8000/api/v1

curl -X POST $B/auth/register -H 'content-type: application/json' \
     -d '{"email":"me@example.com","password":"Correct-Horse-9"}'

TOKEN=$(curl -s -X POST $B/auth/login -H 'content-type: application/json' \
     -d '{"email":"me@example.com","password":"Correct-Horse-9"}' | jq -r .access_token)

# upload
curl -H "Authorization: Bearer $TOKEN" -F file=@report.pdf -F folder=/work $B/files

# download
curl -H "Authorization: Bearer $TOKEN" -OJ $B/files/<id>/content

# share for 1 hour, max 3 downloads, password protected
curl -X POST -H "Authorization: Bearer $TOKEN" -H 'content-type: application/json' \
     -d '{"expires_in_seconds":3600,"max_downloads":3,"password":"open-sesame"}' \
     $B/files/<id>/shares
```

Interactive API docs are at `/docs` when `FILEVAULT_DOCS_ENABLED=true`.

## CLI

| Command | Purpose |
|---|---|
| `filevault serve` | Run the API server |
| `filevault migrate [revision]` | Apply database migrations |
| `filevault create-admin EMAIL` | Create or promote an administrator |
| `filevault generate-secret` / `generate-key [id]` | Generate secrets |
| `filevault rotate-keys` | Re-wrap data keys under the active master key |
| `filevault verify [--limit N]` | Decrypt stored files and check checksums |
| `filevault purge-trash` | Permanently delete expired trashed files |
| `filevault prune` | Delete expired refresh tokens and audit events past retention |
| `filevault export-openapi` | Write the OpenAPI schema |
| `filevault version` | Print the version |
