# DDS explorer: static page + time-trace API (server.py) backed by SQLite.
# Data is not in git. Before building, copy onto the server:
#   data/20261214_dms_combined_fit.csv
#   db/traces.sqlite                     (prebuilt with build_db.py)
#
#   docker compose up -d --build        (see docker-compose.yml)
#   open http://<host>:8765/web/index.html

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

RUN useradd --system --uid 10001 --no-create-home explorer

COPY --chown=explorer server.py ./
COPY --chown=explorer web/ ./web/
COPY --chown=explorer data/20261214_dms_combined_fit.csv ./data/
COPY --chown=explorer db/traces.sqlite ./db/

USER explorer
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/web/index.html', timeout=4)" || exit 1

# bind all interfaces inside the container (server.py defaults to 127.0.0.1)
CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "8765"]
