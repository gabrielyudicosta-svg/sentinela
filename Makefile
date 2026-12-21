.PHONY: help setup lint format typecheck test check simulate-small simulate up down clean

help:  ## lista os comandos
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

setup:  ## cria o ambiente e instala dependências (requer uv)
	uv sync --extra dev

lint:  ## checa estilo com ruff
	uv run ruff check src tests
	uv run ruff format --check src tests

format:  ## formata o código
	uv run ruff format src tests
	uv run ruff check --fix src tests

typecheck:  ## checa tipos com mypy (modo estrito)
	uv run mypy

test:  ## roda os testes
	uv run pytest --cov=sentinela --cov-report=term-missing

check: lint typecheck test  ## tudo o que o CI roda

simulate-small:  ## gera o conjunto pequeno (~0,5 mi de transações, segundos)
	uv run sentinela-sim --config configs/sim_small.yaml --out data/raw

simulate:  ## gera o conjunto de referência (~10 mi de transações, ~15 s)
	uv run sentinela-sim --config configs/sim_default.yaml --out data/raw

up:  ## sobe a infraestrutura (Postgres, Neo4j, Redis, MLflow)
	docker compose up -d

down:  ## derruba a infraestrutura
	docker compose down

clean:  ## remove dados gerados e caches
	rm -rf data/raw/* .pytest_cache .mypy_cache .ruff_cache .coverage
