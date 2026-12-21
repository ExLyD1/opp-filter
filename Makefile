.PHONY: help build up down logs migrate revision seed login test lint format cost psql spend reset backup-db

DB_URL := postgresql+asyncpg://oppfilter:oppfilter_dev@db:5432/oppfilter
TEST_DB_URL := postgresql+asyncpg://oppfilter:oppfilter_dev@db:5432/oppfilter_test
RUN := docker compose run --rm --no-deps -e DATABASE_URL="$(DB_URL)" worker

help:
	@grep -E '^[a-z-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

build:  ## Rebuild the app image
	docker compose build

up:  ## Start db, bot and worker
	docker compose up -d

down:  ## Stop everything
	docker compose down

logs:  ## Tail bot + worker logs
	docker compose logs -f bot worker

migrate:  ## Apply migrations
	$(RUN) alembic upgrade head

revision:  ## Autogenerate a migration: make revision M="add x"
	$(RUN) alembic revision --autogenerate -m "$(M)"

seed:  ## Seed the taxonomy and the shared channel pack
	$(RUN) python -m scripts.seed

login:  ## One-time interactive MTProto login for the monitoring account
	docker compose run --rm --no-deps -it -e DATABASE_URL="$(DB_URL)" worker python -m scripts.login

test:  ## Run the test suite
	docker compose exec -T db psql -U oppfilter -d postgres \
		-c "SELECT 1 FROM pg_database WHERE datname='oppfilter_test'" | grep -q 1 || \
		docker compose exec -T db psql -U oppfilter -d postgres -c "CREATE DATABASE oppfilter_test"
	docker compose run --rm --no-deps -e DATABASE_URL="$(TEST_DB_URL)" worker \
		sh -c "pip install -q -r requirements-dev.txt && python -m pytest -q"

lint:  ## Lint with ruff (see pyproject.toml for the ruleset)
	$(RUN) sh -c "pip install -q -r requirements-dev.txt && ruff check ."

format:  ## Check formatting with ruff
	$(RUN) sh -c "pip install -q -r requirements-dev.txt && ruff format --check ."

cost:  ## Measure real extraction cost per 1,000 posts
	$(RUN) python -m scripts.estimate_cost

psql:  ## Open a psql shell
	docker compose exec db psql -U oppfilter -d oppfilter

spend:  ## Show AI spend by day and stage
	docker compose exec -T db psql -U oppfilter -d oppfilter -c \
		"SELECT day, stage, calls, items, tokens_in, tokens_out, round(usd,4) AS usd \
		 FROM ai_usage ORDER BY day DESC, stage;"

backup-db:  ## Dump Postgres (Railway: railway run pg_dump)
	docker compose exec -T db pg_dump -U oppfilter oppfilter > backup.sql

reset:  ## Drop the database and re-migrate (destructive)
	docker compose down -v
	docker compose up -d db
	sleep 6
	$(MAKE) migrate seed
