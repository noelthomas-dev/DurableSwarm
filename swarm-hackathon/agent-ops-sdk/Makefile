.PHONY: install dev ui test serve stop screenshots docker
install:            ## python deps (uv) + UI deps
	uv sync && cd frontend && npm ci --no-audit --no-fund
ui:                 ## build the dashboard into frontend/dist (served by the backend on 8300 and 8301)
	cd frontend && npm run build
dev:                ## backend on 8300 (local provider) + Vite dev UI on 8301 proxying /api
	AGENT_OPS_UI_PORT=0 scripts/dev_server.sh restart $${AGENT_OPS_PROVIDER:-local}; cd frontend && npx vite --port 8301
serve: ui           ## prod-like, no docker: API 8300 + built UI 8301 in one process
	scripts/dev_server.sh restart $${AGENT_OPS_PROVIDER:-local}
stop:
	scripts/dev_server.sh stop
test:
	uv run pytest
screenshots:        ## Playwright: board + every tab at 1600 px and 390 px -> docs/screenshots/
	uv run python scripts/screenshots.py http://localhost:8301 docs/screenshots
docker:
	cd .. && docker compose up -d --build agent-ops
