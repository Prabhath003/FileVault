# Contributing to FileVault

Thanks for helping! Bug reports, fixes, docs and features are all welcome.

## Workflow

1. Open an issue first for anything non-trivial so we can agree on the approach.
2. Fork and branch from `main` (`feat/share-analytics`, `fix/quota-race`).
3. Set up: `make install && source .venv/bin/activate && pre-commit install`
4. Make your change **with tests**. Run `make check` (ruff, `mypy --strict`, pytest; coverage must stay ≥ 90 %).
5. Update docs and add an entry under *Unreleased* in `CHANGELOG.md`.
6. Open a pull request using the template. **PR titles must follow
   [Conventional Commits](https://www.conventionalcommits.org/)** (`feat: …`, `fix: …`, `docs: …`) — CI enforces this.
7. CI must pass and a maintainer (see `CODEOWNERS`) must approve. We squash-merge.

## Guidelines

- Keep business logic in `services/`; routes stay thin.
- Never log or return secrets, tokens or file contents.
- Schema changes need an Alembic migration that works up **and** down, and must not import application code.
- Changes in `security/` or to the ciphertext format need a clear explanation and extra tests
  (tamper, truncation, wrong key). The on-disk format is versioned — never change it in place.
- Prefer small, focused PRs.

## Reporting security issues

Do not use public issues; see [SECURITY.md](SECURITY.md).

## Code of conduct

Participation is governed by our [Code of Conduct](CODE_OF_CONDUCT.md).
