# mission-control. Env: SPACERACE_API_URL (default http://localhost:8100), SPACERACE_API_TOKEN (or data/token)
export PYTHONPATH := $(CURDIR)/backend
UV ?= uv

.PHONY: install dev api ui build serve test test-live screenshots register status docker

install:
	$(UV) sync
	cd frontend && npm ci

# local dev without docker: API + ingestor on :8200 (autoreload off: the ingestor holds a socket), Vite UI on :8201 (proxies /api)
dev:
	@trap 'kill 0' INT TERM EXIT; \
	MC_UI_PORT=0 $(UV) run python -m mission_control serve & \
	cd frontend && npm run dev -- --port 8201 --strictPort & \
	wait

api:
	MC_UI_PORT=0 $(UV) run python -m mission_control serve

ui:
	cd frontend && npm run dev -- --port 8201 --strictPort

build:
	cd frontend && npm run build

# prod-like: built UI served by the API process on both 8200 and 8201
serve: build
	$(UV) run python -m mission_control serve

test:
	$(UV) run pytest -q

test-live:
	$(UV) run pytest -q -m live -s

screenshots:
	$(UV) run python scripts/screenshots.py --full

register:
	@test -n "$(NAME)" || (echo 'usage: make register NAME="Team Name"  (SPACERACE_PASSCODE in env)'; exit 2)
	$(UV) run python -m mission_control register "$(NAME)"

status:
	$(UV) run python -m mission_control status

docker:
	cd .. && docker compose up -d --build mission-control
