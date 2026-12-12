# agent-ops: FastAPI agent runtime + API (8300) and the built React dashboard (same app, also on 8301).
FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app/backend \
    AGENT_OPS_DB=/data/agent_ops.db AGENT_OPS_STATIC_DIR=/app/frontend/dist AGENT_OPS_CONFIG=/app/config/agents.toml \
    AGENT_OPS_PORT=8300 AGENT_OPS_UI_PORT=8301
WORKDIR /app
RUN pip install --no-cache-dir "fastapi>=0.115" "uvicorn[standard]>=0.30" "httpx>=0.27" "pydantic>=2.8" \
    "jsonschema>=4.23" "anthropic>=0.70" "claude-agent-sdk==0.2.193"
# The Agent SDK drives the `claude` CLI bundled in its wheel (no Node). Fail the build if it does not run here.
RUN python -c "import pathlib, subprocess, claude_agent_sdk as s; \
cli = pathlib.Path(s.__file__).parent / '_bundled' / 'claude'; \
print('claude-agent-sdk', s.__version__, cli, subprocess.run([str(cli), '--version'], check=True, capture_output=True, text=True, timeout=120).stdout.strip())"
# Private, empty cwd + HOME for the agent sessions (no project/user settings, no CLAUDE.md), outside the /data volume.
ENV AGENT_SDK_WORKDIR=/var/lib/agent-sdk
RUN mkdir -p /var/lib/agent-sdk/cwd /var/lib/agent-sdk/home/.claude
COPY backend/ /app/backend/
COPY config/ /app/config/
COPY --from=ui /ui/dist /app/frontend/dist
VOLUME /data
EXPOSE 8300 8301
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8300/api/health',timeout=2)"
CMD ["python", "-m", "agent_ops", "serve"]
