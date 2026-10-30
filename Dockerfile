# One clean environment, so the pipeline runs the same on a laptop and on
# Nebius AI Cloud Serverless AI jobs.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY agent/ ./agent/
COPY pytest.ini ./
COPY tests/ ./tests/

# State lives under /app by default; mount a volume here (or point DB_PATH,
# DIGESTS_DIR and LOGS_DIR at a mounted bucket) to keep history between jobs.
VOLUME ["/app/data", "/app/digests", "/app/logs"]

# All secrets come from environment variables at runtime -- never baked in.
ENV DB_PATH=/app/data/agent.sqlite3 \
    DIGESTS_DIR=/app/digests \
    LOGS_DIR=/app/logs

ENTRYPOINT ["python", "-m", "agent"]
CMD ["run"]
