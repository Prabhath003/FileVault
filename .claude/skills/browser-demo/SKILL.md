---
name: browser-demo
description: Add a browser-only demo of a web project to GitHub Pages, built from main (no gh-pages branch). Use when starting or finishing any project that has a web UI and the user wants a free, always-on public demo, or says "make a Pages demo", "browser-only demo" or "host it on GitHub".
---

# Browser-only demo on GitHub Pages

GitHub Pages serves static files only, so it cannot run a server or database. The demo runs the
**real UI** and replaces the server with a small in-browser backend. It must live in `main` and
be deployed by a workflow, never from a separate branch.

Reference implementation: FileVault (`demo/demo-api.js`, `scripts/build_demo.py`,
`tests/e2e/run-demo.sh`, `docs/browser-demo.md`).

## Decide first

- No web UI, or the product's value is the server itself (heavy compute, shared state between
  users)? Say so and offer a read-only or sample-data demo instead. Do not fake the server.
- Reuse the real UI files. Never copy-and-edit them: a test must fail if the demo's copy differs.

## Steps

1. **Backend shim** (`demo/<name>-api.js`): a *classic* script loaded before the module UI. It
   wraps `window.fetch` and `XMLHttpRequest` for the app's API prefix only; every other request
   passes through. Return the same response shapes and error format as the real server.
2. **Storage**: IndexedDB. Serialise requests (one at a time) so counters and uniqueness checks
   stay consistent. Close the connection on `versionchange` so a "Reset" in one tab is not
   blocked by another.
3. **Crypto, if any**: WebCrypto (needs HTTPS or `localhost`). PBKDF2 for passwords, AES-GCM for
   data, random tokens stored only as SHA-256.
4. **Build script** (`scripts/build_demo.py`, standard library only): copy the UI, add the shim
   script, a strict CSP `<meta>` (`default-src 'none'; script-src 'self'; style-src 'self';
   connect-src 'self'`), and a banner with a **Reset demo data** button. Fail loudly if the
   markup it patches changes.
5. **Relative URLs everywhere.** The site is served under `/<repo>/demo/`, so never use
   `location.origin + "/ui/..."` or root-absolute asset paths (the API prefix is the one
   deliberate exception: the shim intercepts it).
6. **Workflow**: build the docs/site, run the build script into the same output directory, upload
   with `actions/upload-pages-artifact`, deploy with `actions/deploy-pages` **only on `main`**.
   Build on pull requests too. Path filters must include the UI sources, the demo sources, the
   build script **and the workflow file itself**. Repo setting: Pages → Source → *GitHub Actions*.
7. **Tests**: unit tests for the build (files present, copies identical, shim before UI script,
   CSP present, no URLs / `innerHTML` / `eval` in the shim) and a headless-browser journey served
   from a static server **under a sub-path**. Run it in CI.
8. **Docs**: a page that says what it is, how it works, and its limits (data stays in one
   browser, not secure storage, size caps, missing features). Link it from the README.
9. **Label it clearly as a demo** in the UI and never ask for real data.

## Pitfalls we already hit

- A push to a stale remote branch is rejected after its PR merged; start each change from the
  latest `main` and check `git push` output before opening a PR.
- Path filters that omit the workflow file mean action bumps are never tested.
- Opening `index.html` from disk breaks WebCrypto; test over `http://127.0.0.1`.
- Multiple tabs: an open IndexedDB connection blocks `deleteDatabase` (see step 2).
- Share links and "copy link" buttons built from `location.origin` break under a sub-path.

## Definition of done

Live URL opens and the main journey works; CI runs the demo test; the Pages deploy job is green on
`main`; limits are documented; the user has been told what they must click in GitHub settings.
