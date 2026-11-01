SHELL := /bin/bash

.PHONY: install up down run worker worker-dv worker-synthesis worker-sta worker-pnr sta-image sta-smoke pnr-image pnr-smoke migrate-up migration-create test lint logs status

install:
	cd api && uv sync
	cd web && npm install

up:
	docker compose up -d --build

down:
	docker compose down

run:
	@trap 'kill 0' SIGINT; \
	(cd api && uv run uvicorn main:app --reload --port 8000) & \
	(cd web && npm start) & \
	wait

worker:
	cd api && uv run python -m services.hdl_service.worker

worker-dv:
	cd api && uv run python -m services.dv_service.worker

worker-synthesis:
	cd api && uv run python -m services.synthesis_service.worker

worker-sta:
	cd api && uv run python -m services.sta_service.worker

worker-pnr:
	cd api && uv run python -m services.pnr_service.worker

sta-image:
	docker build -t asic-sta -f api/Dockerfile.sta api

sta-smoke:
	docker run --rm asic-sta sta-smoke-test

pnr-image:
	docker build -t asic-pnr -f api/Dockerfile.pnr api

pnr-smoke:
	docker run --rm asic-pnr pnr-smoke-test

migrate-up:
	cd api && uv run alembic -c migrations/$(SERVICE)/alembic.ini upgrade head

migration-create:
	cd api && uv run alembic -c migrations/$(SERVICE)/alembic.ini revision --autogenerate -m "$(MESSAGE)"

test:
	cd api && uv run pytest
	cd web && npm test

lint:
	cd api && uv run ruff check .
	cd web && npm run lint

logs:
	docker compose logs -f

status:
	docker compose ps
