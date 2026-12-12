# mission-control: FastAPI ingestor + query API (8200) and the built React UI (same app, also on 8201).
FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app/backend \
    MC_DB_PATH=/data/mission_control.db MC_TOKEN_FILE=/data/token MC_STATIC_DIR=/app/frontend/dist \
    MC_PORT=8200 MC_UI_PORT=8201
WORKDIR /app
RUN pip install --no-cache-dir "fastapi>=0.115" "uvicorn[standard]>=0.30" "httpx>=0.27" "websockets>=13"
COPY backend/ /app/backend/
COPY scripts/ /app/scripts/
COPY --from=ui /ui/dist /app/frontend/dist
VOLUME /data
EXPOSE 8200 8201
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8200/api/health',timeout=2)"
CMD ["python", "-m", "mission_control", "serve"]
