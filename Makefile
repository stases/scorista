UV ?= uv

.PHONY: setup test lint

setup:
	$(UV) sync --locked

test: setup
	$(UV) run --locked pytest

lint: setup
	$(UV) run --locked ruff check .
	$(UV) run --locked ruff format --check .
