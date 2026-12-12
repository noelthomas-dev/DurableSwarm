# Space Race practice match server (FastAPI). Port 8100.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server_impl/ ./server_impl/
VOLUME ["/data"]
EXPOSE 8100
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8100/v1/health').status==200 else 1)"
CMD ["uvicorn", "server_impl.app.main:app", "--host", "0.0.0.0", "--port", "8100", "--ws", "websockets", "--log-level", "info"]
