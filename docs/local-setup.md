# Run it for free on your own machine

You do not need a cloud account, a hosting plan or a database server. FileVault stores metadata in a
SQLite file and encrypted files in a folder, both inside one Docker volume.

## Requirements

* Docker with Compose (Docker Desktop on Windows/macOS, Docker Engine on Linux)
* `openssl` (preinstalled on Linux/macOS; included with Git for Windows)

## Steps

```bash
git clone https://github.com/Prabhath003/FileVault && cd FileVault
./scripts/setup-local.sh                                  # creates .env with fresh secrets (once)
docker compose -f docker-compose.local.yml up -d --build  # or: make local
```

Open <http://localhost:8000>, choose **Create account**, and register. The first account is the
administrator. Afterwards set `FILEVAULT_ALLOW_REGISTRATION=false` in `.env` and run
`docker compose -f docker-compose.local.yml up -d` to close sign-ups.

By default the port is bound to `127.0.0.1`, so only this computer can reach it.

## Reaching it from other devices

* **Same network:** change the port mapping in `docker-compose.local.yml` to `"8000:8000"`, set
  `FILEVAULT_PUBLIC_BASE_URL` in `.env` to `http://<your-computer-ip>:8000`, and restart. Traffic is plain
  HTTP, so only do this on a network you trust.
* **From anywhere, without paying:** a free private network such as Tailscale, or a free Cloudflare Tunnel,
  can expose the port with HTTPS. These are optional third-party services; FileVault does not need them.

## Backups — read this

Two things must be backed up **together**:

1. **`.env`** — contains the master keys. Without them every stored file is permanently unreadable.
2. **The `filevault-data` volume** — the database and encrypted files.

```bash
docker run --rm -v filevault-data:/data -v "$PWD":/backup alpine \
  tar czf /backup/filevault-data-$(date +%F).tgz -C /data .
```

Store the keys separately from the data archive (for example, keys on a USB stick or in a password manager).

## Upgrading, stopping, removing

```bash
git pull && docker compose -f docker-compose.local.yml up -d --build   # upgrade (migrations run automatically)
docker compose -f docker-compose.local.yml down                         # stop (data is kept)
docker compose -f docker-compose.local.yml down -v                      # stop AND DELETE all data
```

## Not using Docker?

```bash
pip install 'filevault[all]'
export FILEVAULT_SECRET_KEY=$(filevault generate-secret) FILEVAULT_MASTER_KEYS=$(filevault generate-key k1)
filevault migrate && filevault serve --host 127.0.0.1
```
