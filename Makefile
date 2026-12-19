.PHONY: help install lock lint format typecheck test check run migrate docs docker clean
help:  ## Show targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'
install:  ## Create venv from the lockfile (dev + docs tools)
	uv sync --locked --all-extras --all-groups
lock:  ## Refresh uv.lock and requirements.txt after changing dependencies
	uv lock && uv export --no-dev --all-extras --no-emit-project --format requirements-txt -o requirements.txt
lint:  ## Ruff lint + format check
	ruff check . && ruff format --check .
format:  ## Auto-format
	ruff format . && ruff check --fix .
typecheck:  ## mypy (strict)
	mypy
test:  ## Tests with coverage
	pytest --cov
check: lint typecheck test  ## Everything CI runs
run:  ## Dev server with reload
	filevault serve --host 127.0.0.1 --reload
migrate:  ## Apply DB migrations
	filevault migrate
docs:  ## Serve documentation locally
	mkdocs serve
docker:  ## Build image
	docker build -t filevault:dev .
clean:
	rm -rf dist site .coverage .pytest_cache .mypy_cache .ruff_cache
