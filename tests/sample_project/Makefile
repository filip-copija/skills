.PHONY: dev stop migrate migration seed test

dev:
	docker compose up --build

stop:
	docker compose down

migrate:
	docker compose exec api alembic upgrade head

migration:
	docker compose exec api alembic revision --autogenerate -m "$(m)"

seed:
	docker compose exec api python -m scripts.seed

test:
	docker compose run --rm --no-deps api pytest
