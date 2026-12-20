# Browser-only demo

**Try it: <https://prabhath003.github.io/FileVault/demo/>**

The demo is the real FileVault web UI running entirely in your browser, with no server behind it.
It is hosted on GitHub Pages, which only serves static files, so a small script
(`demo/demo-api.js`) answers the UI's `/api/v1` requests inside the page instead of a server.

## What you can do

Everything the [web UI](web-ui.md) does: create an account, upload files (drag and drop), browse
and create folders, search, keep versions, rename or move, trash and restore, and create share
links with an expiry, a password and a download limit.

Open a share link in another tab of **the same browser** to see the public download page. Links
only work in the browser that created them (see below).

## How it works

| Server | Browser demo |
|---|---|
| FastAPI + SQLite/PostgreSQL | `demo-api.js` + **IndexedDB** |
| Chunked AES-256-GCM, keys wrapped by master keys | AES-256-GCM through **WebCrypto**: one random key per file version, wrapped by a non-extractable master key stored in IndexedDB |
| Argon2id password hashes | PBKDF2-SHA256 (210 000 iterations) |
| JWT access + rotating refresh tokens | Random tokens; refresh tokens are single use, and reuse revokes the session |
| Share tokens stored as SHA-256 hashes | Same |

The UI code is **not forked**. `scripts/build_demo.py` copies the real files from
`src/filevault/web/static`, adds `demo-api.js` and a banner, and a test fails if they differ. A
change to the UI therefore changes the demo too.

## Limits and differences

- **Data stays in your browser.** There is no sharing between people or devices. Clearing site
  data deletes everything, and *Reset demo data* in the banner does the same on purpose.
- **Not secure storage.** Anyone who can use your browser profile can use the data. Use the
  [real server](local-setup.md) for anything that matters.
- **Smaller limits:** 25 MiB per file, 100 MiB total, 20 versions per file.
- **Not chunked:** files are encrypted in one piece, so very large files use memory.
- **No admin API, audit log, S3 storage or rate limiting.** The demo has no server to protect.
- **Strict CSP.** The page can only load its own scripts and styles and cannot contact any other
  host; a test checks that `demo-api.js` contains no URLs.

## Build and test locally

```bash
python3 scripts/build_demo.py site        # writes site/demo/
python3 -m http.server --directory site   # open http://127.0.0.1:8000/demo/
tests/e2e/run-demo.sh                     # headless-browser test of the whole journey
```

WebCrypto needs a secure context, so use HTTPS or `localhost`; opening the file directly from disk
will not work.

## Deployment

The `docs` workflow builds the documentation with MkDocs, runs `build_demo.py` into the same
`site/` directory and publishes it to GitHub Pages from `main`, so the docs and the demo ship
together. No extra branch is needed. The demo job in CI runs `tests/e2e/run-demo.sh` on every
pull request.
