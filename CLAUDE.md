# Project conventions

## Layout

- `src/filevault/` — the service (FastAPI). `src/filevault/web/static/` — the web UI (plain ES modules, no build step).
- `demo/` — the browser-only demo backend. `scripts/build_demo.py` assembles it with the real UI.
- `docs/` — MkDocs site. `tests/` — pytest; `tests/e2e/` — Playwright browser tests.

## Browser-only demo (applies to every project)

Every project we build gets a browser-only demo for GitHub Pages **that lives in `main`**, not in a
separate branch (no `gh-pages`). It is built by the Pages workflow from `main` (Pages source:
"GitHub Actions"), served next to the docs at `/<repo>/demo/`, and tested in CI.

- Reuse the real UI code; never fork it. The demo only supplies a replacement for the API.
- Keep all data in the browser (IndexedDB), use no third-party services, and label it clearly as a demo.
- Document its limits (see `docs/browser-demo.md`).

## Checks before pushing

```bash
ruff check . && ruff format --check . && mypy && pytest -q
tests/e2e/run.sh && tests/e2e/run-demo.sh   # need Node + Playwright
```

Open PRs only when asked. Use Conventional Commit titles. Never skip or weaken a test to get green.
