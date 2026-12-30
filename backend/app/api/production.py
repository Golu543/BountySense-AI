"""Single-worker same-origin host. Development entry points remain independent."""
import asyncio
from collections import deque
from html import escape
import logging
from math import ceil
import os
from pathlib import Path
import re
import sqlite3
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.staticfiles import StaticFiles
import uvicorn

from . import advanced, miner
from .. import container_start, miner_trace
from ..integrations.github.storage import validate_existing

DIST = Path(__file__).resolve().parents[3] / "frontend" / "dist"
PAGES = ("/", "/discover", "/saved", "/history", "/analytics", "/evidence", "/settings")
SEARCH = {"/v1/search", "/v2/search", "/v3/opportunities", "/miner/v1/search"}
BODY_LIMIT = 16 * 1024
SECURITY = {
    "Content-Security-Policy": "default-src 'self'; base-uri 'none'; object-src 'none'; "
                               "frame-ancestors 'none'; form-action 'self'; style-src 'self' 'unsafe-inline'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cache-Control": "no-store",
}
log = logging.getLogger("uvicorn.error")


def integer(name, default, maximum):
    value = os.getenv(name, str(default))
    if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= maximum:
        raise ValueError(f"Invalid {name}")
    return int(value)


def allowed_hosts():
    hosts = {h.strip().lower() for h in os.getenv(
        "BOUNTYSENSE_HOSTS", "localhost,127.0.0.1").split(",")}
    if any(not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,252}", h) or ".." in h for h in hosts):
        raise ValueError("Use comma-separated bare hostnames or IPv4 addresses")
    return hosts


class Guard:
    """Bound HTTP work before parsing JSON. One global search budget across aliases."""

    def __init__(self, app, hosts, limit):
        self.app, self.hosts, self.limit = app, hosts, limit
        self.window = deque()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = monotonic()
        request_id = (miner_trace.current.get() or {}).get("request_id") or uuid4().hex
        sent = False

        async def secure(message):
            nonlocal sent
            if message["type"] == "http.response.start":
                sent = True
                headers = MutableHeaders(scope=message)
                headers.update(SECURITY)
                headers["X-Request-ID"] = request_id
                elapsed = (monotonic() - started) * 1000
                headers["Server-Timing"] = f"app;dur={elapsed:.1f}"
                log.info("request_id=%s status=%d elapsed_ms=%.1f", request_id, message["status"], elapsed)
            await send(message)

        async def reject(status, code, delay=0):
            response = miner.failure(status, code, "Request could not be processed.", delay)
            await response(scope, receive, secure)

        headers = Headers(scope=scope)
        hosts = headers.getlist("host")
        if len(hosts) != 1 or not re.fullmatch(r"[\w.-]+(?::\d{1,5})?", hosts[0]) or (
                hosts[0].split(":")[0].lower() not in self.hosts):
            return await reject(400, "invalid_host")
        route = scope["path"]
        if route.startswith("/api/"):
            route = route[4:]
        if scope["method"] == "POST" and route in SEARCH:
            if headers.get("sec-fetch-site") == "cross-site":
                return await reject(403, "cross_site")
            now = monotonic()
            while self.window and now - self.window[0] >= 60:
                self.window.popleft()
            if len(self.window) >= self.limit:
                return await reject(429, "search_limit", max(1, ceil(60 - now + self.window[0])))
            self.window.append(now)

        lengths = headers.getlist("content-length")
        if lengths and (len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,10}", lengths[0])
                        or "transfer-encoding" in headers):
            return await reject(400, "invalid_length")
        if lengths and int(lengths[0]) > BODY_LIMIT:
            return await reject(413, "body_too_large")
        if headers.get("content-encoding", "identity").lower() != "identity":
            return await reject(415, "unsupported_encoding")
        if scope["method"] == "POST" and route in SEARCH:
            if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                return await reject(415, "expected_json")

        # Enforce the same cap for streamed bodies without a declared length.
        body = bytearray()
        try:
            async with asyncio.timeout(10):
                while True:
                    event = await receive()
                    if event["type"] == "http.disconnect":
                        return
                    chunk = event.get("body", b"")
                    if len(body) + len(chunk) > BODY_LIMIT:
                        return await reject(413, "body_too_large")
                    body.extend(chunk)
                    if not event.get("more_body"):
                        break
        except TimeoutError:
            return await reject(408, "body_timeout")

        delivered = False

        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        try:
            await self.app(scope, replay, secure)
        except Exception:
            # Avoid logging exception strings, request data, URLs or tracebacks.
            log.error("request_id=%s internal_failure", request_id)
            if sent:
                raise RuntimeError("Response interrupted") from None
            await reject(500, "internal_error")


def create_app(dist=DIST):
    dist = Path(dist)
    if not (dist / "index.html").is_file() or not (dist / "assets").is_dir():
        raise RuntimeError("Build the frontend before starting the combined host")
    docs = os.getenv("BOUNTYSENSE_DOCS", "0") == "1"
    app = FastAPI(title="BountySense AI", version="0.10.0", redirect_slashes=False,
                  docs_url=None, redoc_url=None, openapi_url="/openapi.json" if docs else None)
    app.add_middleware(Guard, hosts=allowed_hosts(), limit=integer("BOUNTYSENSE_SEARCH_RPM", 6, 60))
    app.add_middleware(miner_trace.Trace)
    app.add_exception_handler(sqlite3.Error, miner.unavailable)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc):
        route = request.url.path.removeprefix("/api")
        if route == "/v3/opportunities":
            return miner.failure(422, "invalid_profile", "Check skills, USD bounds and preferences.")
        if route == "/miner/v1/search":
            miner_trace.validation(exc)
            return miner.failure(422, "invalid_request", "Expected a JSON object with one query string.")
        # Retain the legacy detail array without echoing input or custom field names.
        return JSONResponse({"detail": [{"loc": ["body"], "msg": "Invalid request",
                                         "type": "value_error"}]}, status_code=422)

    api = APIRouter()
    # Including a whole FastAPI app router also imports its development docs.
    api.get("/health")(lambda: {"status": "ok", "version": advanced.app.version})
    api.get("/v1/demo")(advanced.base.demo)
    api.post("/v1/search")(advanced.base.search)
    api.post("/v2/search")(advanced.advanced)
    api.get("/ready")(miner.ready)
    api.post("/miner/v1/search", response_model=miner.SearchAnswer, response_class=miner.MinerJSON)(miner.search)
    api.post("/v3/opportunities")(miner.opportunities)
    app.include_router(api)
    app.include_router(api, prefix="/api", include_in_schema=False)

    # Diagnostics stay confined to the existing opt-in local development server.
    if docs:
        @app.get("/docs", include_in_schema=False, response_class=HTMLResponse)
        async def documentation():
            paths = app.openapi()["paths"]
            rows = "".join(f"<li>{method.upper()} {escape(path)}</li>"
                           for path, methods in paths.items() for method in methods)
            return f'<h1>BountySense AI</h1><ul>{rows}</ul><a href="/openapi.json">OpenAPI schema</a>'

    async def dashboard():
        return FileResponse(dist / "index.html")

    for page in PAGES:
        app.add_api_route(page, dashboard, methods=["GET", "HEAD"], include_in_schema=False)

    @app.get("/mark.svg", include_in_schema=False)
    async def icon():
        return FileResponse(dist / "mark.svg")

    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    return app


def check_storage(store):
    # Run only as the application user. Fail before binding a port.
    try:
        if container_start.persistent_path(store.path):
            container_start.prepare_volume()
        existing = store.path.exists()
        for suffix in ("", "-journal", "-wal", "-shm"):
            path = Path(str(store.path) + suffix)
            if path.is_symlink() or (path.exists() and (
                    not existing or not path.is_file() or path.stat().st_nlink != 1 or not os.access(path, os.W_OK))):
                raise PermissionError
        if existing:
            validate_existing(store)
        with store.transaction() as db:
            if not os.access(store.path.parent, os.W_OK | os.X_OK):
                raise PermissionError
            # Force SQLite to exercise a write transaction without changing any records.
            db.execute("UPDATE lease SET until=until WHERE 0")
    except (OSError, sqlite3.Error):
        raise SystemExit("SQLite storage unavailable or incompatible") from None


def main():
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        raise SystemExit("Refusing to serve as root")
    check_storage(miner.provider.github.store)
    # The launcher deliberately ignores forwarded client addresses and WEB_CONCURRENCY.
    for name in ("httpx", "httpcore", "urllib3"):
        logging.getLogger(name).setLevel(logging.ERROR)
    uvicorn.run(create_app(), host=os.getenv("BOUNTYSENSE_BIND", "127.0.0.1"),
                port=integer("PORT", 8000, 65535), workers=1, proxy_headers=False,
                access_log=False, limit_concurrency=32, timeout_keep_alive=5,
                timeout_graceful_shutdown=45, ws="none", server_header=False)


if __name__ == "__main__":
    main()
