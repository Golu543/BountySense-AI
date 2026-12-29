FROM node:24-bookworm-slim AS dashboard
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim-bookworm AS runtime
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000 BOUNTYSENSE_BIND=0.0.0.0 BOUNTYSENSE_DB=/data/public.sqlite3
WORKDIR /app
COPY backend/requirements.txt /app/backend/requirements.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: -r backend/requirements.txt \
    && python -m pip check \
    && test -x /usr/bin/setpriv \
    && groupadd --gid 10001 bounty \
    && useradd --no-create-home --uid 10001 --gid 10001 bounty \
    && install -d -o 10001 -g 10001 -m 0700 /data
COPY backend/__init__.py backend/
COPY backend/app/ backend/app/
COPY backend/tests/fixtures/demo_rank.json backend/tests/fixtures/
COPY --from=dashboard /ui/dist/ frontend/dist/
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import http.client,os; c=http.client.HTTPConnection('127.0.0.1',int(os.environ['PORT']),timeout=3); c.request('GET','/health',headers={'Host':os.getenv('BOUNTYSENSE_HOSTS','localhost').split(',')[0].strip()}); raise SystemExit(c.getresponse().status!=200)"]
STOPSIGNAL SIGTERM
CMD ["python", "-I", "-S", "/app/backend/app/container_start.py"]
