.PHONY: setup login inspect dev test lint benchmark docker-build docker-up docker-down
setup:
	bash scripts/bootstrap_wsl.sh
login:
	python -m app.cli login
inspect:
	python -m app.cli inspect
dev:
	python -m app.cli serve
test:
	python -m pytest
lint:
	ruff check .
	ruff format --check .
benchmark:
	python scripts/benchmark.py --requests 20 --concurrency 1 --stream
docker-build:
	docker compose build
docker-up:
	docker compose up -d
docker-down:
	docker compose down
