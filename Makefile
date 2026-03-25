.PHONY: setup install test run clean

setup:
	bash scripts/bootstrap.sh

install:
	pip install -e ".[dev]"

test:
	pytest tests/

run:
	python main.py

clean:
	rm -rf .venv
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type d -name ".pytest_cache" -exec rm -rf {} +
