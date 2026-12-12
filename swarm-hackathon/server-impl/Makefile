.PHONY: dev test docker-up docker-down
dev:            ## run locally with autoreload on :8100
	DATA_DIR=./data-runtime .venv/bin/uvicorn server_impl.app.main:app --host 0.0.0.0 --port 8100 --reload
test:           ## run the full pytest suite
	.venv/bin/python -m pytest -q
docker-up:      ## build + start via the root compose file
	cd .. && docker compose up -d --build server-impl
docker-down:
	cd .. && docker compose stop server-impl
