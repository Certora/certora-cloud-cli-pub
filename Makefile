PYTHON_SOURCES = src packages tests

# Requires: uv (https://docs.astral.sh/uv/getting-started/installation/)
#           certora-cloud CLI: uv tool install certora-cloud

# Run all recipes under bash with pipefail so failures mid-pipe (e.g. `uv export
# | grep ...`) abort the recipe instead of being masked by the trailing command's
# exit status.
SHELL := bash
.SHELLFLAGS := -eo pipefail -c

# ============================================================================
# Defaults
# ============================================================================

.PHONY: default
default: check

# Two-phase: prek (every lint, continue-past-failure inside prek) then tests.
# If `lint` fails, `test` does not run — that is the intentional fail-fast at
# the Make boundary. prek has already reported every lint failure by then.
.PHONY: check
check: lint test

.PHONY: check-all
check-all: lint test coverage

.PHONY: fmt
fmt: ruff-fix ruff-fmt

# ============================================================================
# Install / Dependency management
# ============================================================================

.PHONY: install
install: build
	uv sync --all-packages --all-extras

.PHONY: update
update:
	uv sync --all-packages --all-extras -U

.PHONY: update-deps
update-deps:
	uv lock --upgrade
	uv sync --all-packages --all-extras

.PHONY: lock
lock:
	uv lock

.PHONY: lock-check
lock-check:
	uv lock --check

# ============================================================================
# Linting — Python
# ============================================================================

.PHONY: ruff
ruff:
	uv run ruff check $(PYTHON_SOURCES)

.PHONY: ruff-fix
ruff-fix:
	uv run ruff check --fix --unsafe-fixes $(PYTHON_SOURCES)

.PHONY: ruff-fmt
ruff-fmt:
	uv run ruff format $(PYTHON_SOURCES)

.PHONY: ruff-fmt-check
ruff-fmt-check:
	uv run ruff format --check --diff $(PYTHON_SOURCES)

.PHONY: mypy
mypy:
	uv run mypy $(PYTHON_SOURCES)

.PHONY: pyright
pyright:
	uv run pyright

.PHONY: type-check
type-check: mypy pyright

.PHONY: codespell
codespell:
	uv run codespell

# ============================================================================
# Linting — Aggregate
# ============================================================================

# Canonical lint runner. prek owns every lint (ruff, ruff-fmt, mypy, pyright,
# codespell, uv-lock-check, pre-commit-hooks). Hooks at equal priority run in
# parallel; see .pre-commit-config.yaml for the ladder.
.PHONY: pre-commit
pre-commit:
	uv run prek run --all-files

# Sequential per-tool chain. Kept for local debugging when a developer wants
# to see one tool's output uncluttered. Not used by `make check`.
.PHONY: lint-py
lint-py: ruff ruff-fmt-check type-check codespell

# `make lint` is an alias for `make pre-commit`. pyright moved INTO prek (see
# .pre-commit-config.yaml), so there is nothing to chain afterwards. The
# per-tool targets (mypy, pyright, ruff, ruff-fix, ruff-fmt, ruff-fmt-check,
# codespell) above stay for ad-hoc use and for `make lint-py`.
.PHONY: lint
lint: pre-commit

# ============================================================================
# Testing
# ============================================================================

.PHONY: test
test: pytest

.PHONY: pytest
pytest:
	uv run pytest

.PHONY: coverage
coverage:
	uv run pytest --cov-report=html

# ============================================================================
# Build
# ============================================================================

.PHONY: build
build:
	SOURCE_DATE_EPOCH=315532800 uv build

# ============================================================================
# Requirements export
# ============================================================================

.PHONY: requirements
requirements:
	uv export --color never --no-editable --no-dev --no-emit-project --no-emit-workspace | grep -v './' > requirements.txt

# ============================================================================
# Security / Audit
# ============================================================================

.PHONY: sec-check
sec-check:
	uv audit

# List outdated run-time packages (excluding installation tools)
.PHONY: list-outdated
list-outdated:
	@uv pip list --outdated

# ============================================================================
# Clean
# ============================================================================

.PHONY: clean
clean:
	rm -rf .pytest_cache
	rm -rf .mypy_cache
	rm -rf .coverage
	rm -f requirements*.txt
	find . -type d -name '__pycache__' | xargs --no-run-if-empty rm -rf
	find . -type d -name '*.egg-info' | xargs --no-run-if-empty rm -rf
	find . -type d -name 'cdk.out' | xargs --no-run-if-empty rm -rf

.PHONY: cleanall
cleanall: clean
	rm -rf .venv dist .eggs
