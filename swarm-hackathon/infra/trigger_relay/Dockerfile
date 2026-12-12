FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY relay.py .
ENV RELAY_STATE=/data/relay_state.json
VOLUME /data
EXPOSE 8430
CMD ["python", "-u", "relay.py"]
