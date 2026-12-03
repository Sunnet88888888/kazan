.PHONY: up migrate seed test stop
up:
	docker compose up -d --build
migrate:
	docker compose exec backend alembic upgrade head
seed:
	docker compose exec backend python -m app.seed
test:
	docker compose exec backend python -m pytest -q
stop:
	docker compose stop
