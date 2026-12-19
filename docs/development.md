# Development

```bash
git clone https://github.com/Prabhath003/FileVault && cd FileVault
make install            # uv sync --locked: exact, reproducible toolchain
source .venv/bin/activate
make check              # ruff, mypy --strict, pytest with coverage (≥ 90 %)
make run                # dev server with reload
```

After changing dependencies in `pyproject.toml` run `make lock` and commit both `uv.lock` and
`requirements.txt` (CI fails if they are stale). Python 3.11+ is required. Tests use SQLite and a temporary directory; S3 is mocked with `moto`.

## Database migrations

```bash
python - <<'PY'
from alembic import command
from filevault.migrate import alembic_config
command.revision(alembic_config("sqlite:///./tmp.db"), message="describe change", autogenerate=True)
PY
```

Review the generated file (do not import application code in migrations), then test both directions with
`filevault migrate` and `alembic downgrade`. CI also runs the migrations against PostgreSQL and fails if
models and migrations drift.

## CI/CD

| Workflow | Trigger | What it does |
|---|---|---|
| `ci.yml` | PR, push to `main` | ruff, mypy, tests on 3.11–3.13, PostgreSQL migration check, headless-browser test of the web UI, `pip-audit`, wheel + Docker build with container smoke test |
| `dependency-review.yml` | PR | Blocks PRs introducing vulnerable dependencies |
| `pr-title.yml` | PR | Enforces Conventional Commit titles |
| `docs.yml` | `docs/**` changes | Builds docs strictly; deploys to GitHub Pages from `main` |
| `release.yml` | tag `vX.Y.Z` | Verifies version + changelog, tests, builds, publishes multi-arch image to GHCR with provenance, creates the GitHub release; optional PyPI |

CodeQL code scanning is provided by GitHub's *default setup* (Settings → Code security), so there is no CodeQL workflow in the repository; the two cannot be enabled together.

### Recommended branch protection for `main`

Require pull requests, at least one review (CODEOWNERS), the **CI passed** status check, up-to-date branches and linear history; disallow force pushes.

## Releasing

1. Move *Unreleased* entries in `CHANGELOG.md` under a new `## [X.Y.Z] - date` heading.
2. Bump `version` in `pyproject.toml`.
3. Merge, then `git tag vX.Y.Z && git push origin vX.Y.Z`.

PyPI publishing is opt-in: configure a trusted publisher and set the repository variable `PUBLISH_TO_PYPI=true`.
