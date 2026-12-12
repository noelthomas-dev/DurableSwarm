FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
ENV PROXY_DB=/data/proxy.db PROXY_PORT=8420
VOLUME /data
EXPOSE 8420
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PROXY_PORT}"]
