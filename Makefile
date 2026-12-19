.PHONY: help install lint format typecheck test check run migrate docs docker clean
help:  ## Show targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'
install:  ## Create venv and install dev dependencies
	uv venv .venv && uv pip install -e ".[all]" --group dev --group docs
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
