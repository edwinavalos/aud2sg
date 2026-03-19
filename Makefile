.PHONY: install test lint run credentials

install:
	python3 -m venv .venv
	.venv/bin/pip install -e ".[dev]"

test:
	.venv/bin/pytest tests/ -v

lint:
	.venv/bin/ruff check .

run:
	.venv/bin/python server.py

credentials:
	.venv/bin/python -u setup_credentials.py
