# Team control daemon (deterministic 1 s loop + approved-plans endpoint on 8410).
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    CONTROLLER_DB=/data/controller.db \
    CONTROLLER_COMPANY_FILE=/data/company.json \
    CONTROLLER_PLANS_INBOX=/data/plans/inbox \
    CONTROLLER_HTTP_HOST=0.0.0.0 \
    CONTROLLER_HTTP_PORT=8410
RUN pip install --no-cache-dir "httpx>=0.27" "websockets>=13"
COPY tools/ ./tools/
COPY sim/ ./sim/
COPY astro/ ./astro/
COPY flight_sw/ ./flight_sw/
COPY site_sw/ ./site_sw/
COPY controller/ ./controller/
COPY config/ ./config/
COPY designs/ ./designs/
VOLUME ["/data"]
EXPOSE 8410
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8410/health').status==200 else 1)"
CMD ["sh", "-c", "exec python -m controller run --config ${CONTROLLER_CONFIG:-config/controller.toml}"]
