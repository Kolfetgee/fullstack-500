SHELL := /bin/bash
COMPOSE := docker compose

.PHONY: help up down restart ps logs config migrate db-check test lint clean-cache

help:
	@echo "FULLSTACK-500 (M5) — Available targets:"
	@echo "  make config    - Validate docker-compose.yml configuration"
	@echo "  make up        - Build and start db, backend, frontend containers"
	@echo "  make down      - Stop and remove containers (preserves volumes)"
	@echo "  make restart   - Restart all containers (preserves volumes)"
	@echo "  make ps        - Show container status"
	@echo "  make logs      - Show recent logs for all services"
	@echo "  make migrate   - Check isolated demo schema in backend container"
	@echo "  make db-check  - Verify 17 tables, 7 append-only triggers, and seed counts"
	@echo "  make test      - Run backend Pytest suite in backend container"
	@echo "  make lint      - Run TypeScript check in frontend and syntax check in backend"

config:
	$(COMPOSE) config --quiet && echo "Docker Compose config: OK"

up:
	$(COMPOSE) up -d --build

down:
	$(COMPOSE) down

restart:
	$(COMPOSE) restart

ps:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs --tail=100

migrate:
	$(COMPOSE) exec -T backend python -m app.bootstrap

db-check:
	$(COMPOSE) exec -T db psql -U store_demo -d store_demo -c "\dt public.*"
	$(COMPOSE) exec -T db psql -U store_demo -d store_demo -c "SELECT event_object_table, trigger_name FROM information_schema.triggers WHERE trigger_schema = 'public' ORDER BY event_object_table;"
	$(COMPOSE) exec -T db psql -U store_demo -d store_demo -c "SELECT 'store_tiers' AS tbl, COUNT(*) FROM store_tiers UNION ALL SELECT 'location_templates', COUNT(*) FROM location_templates UNION ALL SELECT 'products', COUNT(*) FROM products;"

test:
	$(COMPOSE) exec -T backend pytest -v

lint:
	$(COMPOSE) exec -T frontend npm run lint
	$(COMPOSE) exec -T frontend npm run typecheck
	$(COMPOSE) exec -T backend python -m compileall -q app alembic tests
