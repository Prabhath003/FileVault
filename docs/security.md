# Security model

## What is protected

| Threat | Mitigation |
|---|---|
| Stolen disk / bucket / backup of blobs | Everything stored is AES-256-GCM ciphertext under per-file keys |
| Stolen database only | Data keys are wrapped; passwords are Argon2id; share tokens are stored as SHA-256 hashes |
| Stolen database **and** master keys **and** blobs | Full compromise — protect master keys separately (secret manager / KMS) |
| Tampering with stored files | Per-chunk authentication; corrupt data is never released and the connection is aborted |
| Account enumeration | Identical login errors and constant-time verification for unknown users |
| Brute force | Per-IP rate limits on auth endpoints and share downloads |
| Stolen refresh token | Single-use rotation; replay revokes the entire session family |
| Cross-user access | Every query is scoped to the owner; others get `404` |
| Path traversal | Names/folders are normalised; storage keys are server-generated and validated |
| XSS in the web UI | Strict same-origin CSP, no inline code/`innerHTML`, share tokens kept in the URL fragment |
| Browser content sniffing / XSS via stored files | Downloads are always `application/octet-stream` attachments with `nosniff` and a locked-down CSP |
| Header spoofing | `X-Forwarded-For` honoured only from `FILEVAULT_TRUSTED_PROXIES` |

## Not in scope

* Server operators can read data while it is being processed (this is server-side encryption, not end-to-end).
* File names and metadata are not encrypted.
* No malware scanning of uploads.

## Hardening checklist

- [ ] Serve only over HTTPS (terminate TLS at a reverse proxy) and set `FILEVAULT_PUBLIC_BASE_URL` to the https URL
- [ ] Keep master keys outside the database host; back them up separately
- [ ] `FILEVAULT_ALLOW_REGISTRATION=false` after creating accounts
- [ ] `FILEVAULT_DOCS_ENABLED=false` and block `/metrics` from the internet
- [ ] Set `FILEVAULT_TRUSTED_PROXIES` to your proxy addresses (never `*` on an exposed port)
- [ ] Use PostgreSQL and a dedicated database user
- [ ] Run the provided image (non-root, read-only root filesystem, no capabilities)
- [ ] Alert on `auth.refresh_reuse` and bursts of `auth.login_failed` in `/admin/audit`
- [ ] Run `filevault verify` periodically

See [SECURITY.md](https://github.com/Prabhath003/FileVault/blob/main/SECURITY.md) for how to report vulnerabilities.
