.PHONY: install migrate seed reset run run-mock mcp worker test docker docker-products

PYTHON ?= python3

install:
	$(PYTHON) -m pip install -r requirements.txt

migrate:
	$(PYTHON) -m alembic upgrade heads

seed:
	$(PYTHON) -m neo_erp.seed

reset:
	$(PYTHON) -m neo_erp.seed --reset

run: seed
	$(PYTHON) -m uvicorn neo_erp.main:app --reload --port 8000

run-mock: seed
	NEO_ERP_LLM_PROVIDER=mock $(PYTHON) -m uvicorn neo_erp.main:app --reload --port 8000

mcp:
	$(PYTHON) -m neo_erp.mcp_server

test:
	$(PYTHON) -m pytest

docker:
	docker compose up --build

docker-products:
	docker compose --profile products up --build

worker:
	$(PYTHON) -m neo_erp.platform.worker
