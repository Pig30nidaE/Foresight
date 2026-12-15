COMPOSE := docker compose
ORACLE_ENV_FILE := deploy/oracle/.env.oracle
ORACLE_COMPOSE := ORACLE_ENV_FILE=$(ORACLE_ENV_FILE) docker compose --env-file $(ORACLE_ENV_FILE) -f docker-compose.oracle.yml
DB_SERVICE := db
DB_USER := foresight
DB_NAME := foresight
DB_URL_SYNC_HOST := postgresql://foresight:foresight@localhost:5432/foresight

.PHONY: help up down restart logs logs-backend logs-frontend logs-db build rebuild ps clean db-wait db-migrate db-migrate-host db-psql db-reset-dev nuke-stale oracle-env oracle-up oracle-down oracle-logs oracle-ps

help:
	@echo "Foresight Docker commands"
	@echo "  make up              - Start db, backend, frontend in detached mode"
	@echo "  make down            - Stop and remove containers"
	@echo "  make restart         - Restart all services"
	@echo "  make build           - Build images"
	@echo "  make rebuild         - Rebuild images without cache"
	@echo "  make logs            - Tail all service logs"
	@echo "  make logs-backend    - Tail backend logs"
	@echo "  make logs-frontend   - Tail frontend logs"
	@echo "  make logs-db         - Tail database logs"
	@echo "  make ps              - Show service status"
	@echo "  make clean           - Stop and remove volumes"
	@echo "  make db-wait         - Wait until postgres is healthy"
	@echo "  make db-migrate      - Run Alembic upgrade head in backend container"
	@echo "  make db-migrate-host - Run Alembic from host using localhost:5432"
	@echo "  make db-psql         - Open psql shell in db container"
	@echo "  make db-reset-dev    - Reset DB (dev only, requires APP_ENV=development CONFIRM_RESET=YES)"
	@echo "  make nuke-stale      - Remove legacy named containers"
	@echo "  make oracle-env      - Create OCI VM env file from template if missing"
	@echo "  make oracle-up       - Start OCI VM backend/Postgres/Caddy stack"
	@echo "  make oracle-down     - Stop OCI VM stack"
	@echo "  make oracle-logs     - Tail OCI VM stack logs"
	@echo "  make oracle-ps       - Show OCI VM stack status"

up:
	$(COMPOSE) up -d --build --renew-anon-volumes

build:
	$(COMPOSE) build

rebuild:
	$(COMPOSE) build --no-cache

down:
	$(COMPOSE) down

restart: down up

logs:
	$(COMPOSE) logs -f

logs-backend:
	$(COMPOSE) logs -f backend

logs-frontend:
	$(COMPOSE) logs -f frontend

logs-db:
	$(COMPOSE) logs -f $(DB_SERVICE)

ps:
	$(COMPOSE) ps

clean:
	$(COMPOSE) down -v --remove-orphans

db-wait:
	@echo "Waiting for Postgres to be healthy..."
	@for i in $$(seq 1 60); do \
		STATUS=$$($(COMPOSE) ps --format json | python3 -c "import sys, json; data=json.load(sys.stdin); print(next((x.get('Health','') for x in data if x.get('Service')=='$(DB_SERVICE)'), ''))"); \
		if [ "$$STATUS" = "healthy" ]; then echo "Postgres is healthy"; exit 0; fi; \
		sleep 1; \
	done; \
	echo "Postgres did not become healthy in time"; exit 1

db-migrate: db-wait
	$(COMPOSE) exec backend alembic -c alembic.ini upgrade head

db-migrate-host:
	cd backend && DATABASE_URL_SYNC=$(DB_URL_SYNC_HOST) alembic -c alembic.ini upgrade head

db-psql:
	$(COMPOSE) exec $(DB_SERVICE) psql -U $(DB_USER) -d $(DB_NAME)

db-reset-dev:
	@if [ "$$APP_ENV" != "development" ]; then echo "Refusing reset: APP_ENV must be development"; exit 1; fi
	@if [ "$$CONFIRM_RESET" != "YES" ]; then echo "Refusing reset: set CONFIRM_RESET=YES"; exit 1; fi
	$(COMPOSE) exec backend python -c "import asyncio; from app.db.session import engine; from app.db.base import Base; exec(\"async def run():\\n    async with engine.begin() as conn:\\n        await conn.run_sync(Base.metadata.drop_all)\\n        await conn.run_sync(Base.metadata.create_all)\"); asyncio.run(run())"
	$(COMPOSE) exec backend alembic -c alembic.ini upgrade head

nuke-stale:
	-docker rm -f foresight-db foresight-backend foresight-frontend

oracle-env:
	@if [ ! -f "$(ORACLE_ENV_FILE)" ]; then \
		cp deploy/oracle/.env.oracle.template "$(ORACLE_ENV_FILE)"; \
		echo "Created $(ORACLE_ENV_FILE). Edit it before running make oracle-up."; \
	else \
		echo "$(ORACLE_ENV_FILE) already exists."; \
	fi

oracle-up:
	./scripts/oracle-vm-deploy.sh

oracle-down:
	$(ORACLE_COMPOSE) down

oracle-logs:
	$(ORACLE_COMPOSE) logs -f

oracle-ps:
	$(ORACLE_COMPOSE) ps
