"""Opt-in local Miner host. The previous entry points remain unchanged."""
import asyncio
import logging
import os
import sqlite3
import time
from threading import BoundedSemaphore
from ipaddress import ip_address
from uuid import uuid4

import httpx
from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import advanced
from .. import miner_trace
from ..integrations.github.miner import GitHub, Limited
from ..integrations.github.storage import Busy, local_store
from ..services.opportunities import Profile, report
from ..services import tavily
from ..services.miner_query import Unsupported
from ..services.public_search import Missing, Paused, PublicSearch, route
from ..services.telegraph import BountyProvider, SearchAnswer, SearchRequest

log = logging.getLogger(__name__)
DEADLINE = 35
app = FastAPI(title="BountySense Miner", version="0.9.0")
app.include_router(advanced.app.router)
provider = BountyProvider(GitHub(
    checks=int(os.getenv("BOUNTYSENSE_CHECKS", "4")),
    store=local_store(), ttl=int(os.getenv("BOUNTYSENSE_TTL", "600")),
    token=os.getenv("GITHUB_TOKEN"),
    pages=int(os.getenv("BOUNTYSENSE_PAGES", "2")), diversify=True))
public = PublicSearch(web_key=os.getenv("BRAVE_SEARCH_API_KEY"),
                      tavily_client=tavily.Client.configured(provider.github.store))
# No extra outbound concurrency. Allow two short waits for a public cache fill.
public_waiters = BoundedSemaphore(2)


@app.middleware("http")
async def timing(request: Request, call_next):
    request_id = (miner_trace.current.get() or {}).get("request_id") or uuid4().hex
    started = time.perf_counter()
    response = await call_next(request)
    elapsed = round((time.perf_counter() - started) * 1000, 1)
    response.headers["X-Request-ID"] = request_id
    response.headers["Server-Timing"] = f"app;dur={elapsed}"
    log.info("request_id=%s status=%d elapsed_ms=%s", request_id, response.status_code, elapsed)
    return response


@app.exception_handler(sqlite3.Error)
async def unavailable(request, exc):
    return failure(503, "storage_unavailable", "Local state is unavailable.")


@app.get("/diagnostics", include_in_schema=False)
async def diagnostics(request: Request):
    if os.getenv("BOUNTYSENSE_DIAGNOSTICS") != "1" or not request.client:
        return failure(404, "not_found", "Not found.")
    try:
        if not ip_address(request.client.host).is_loopback:
            return failure(404, "not_found", "Not found.")
    except ValueError:
        return failure(404, "not_found", "Not found.")
    gh = provider.github
    return {"github": {"counts": dict(gh.stats), "last_scan": gh.progress,
                       "quotas": gh.quota.status()},
            "public_host_wait_seconds": {host: max(0, round(until - time.monotonic(), 1))
                                         for host, until in public.next_read.items()}}


def failure(status, code, message, retry=0):
    miner_trace.mark(rejection=code)
    log.info("miner status=%d code=%s", status, code)
    headers = {"Retry-After": str(retry)} if retry else {}
    return JSONResponse({"error": {"code": code, "message": message}},
                        status_code=status, headers=headers)


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError):
    if request.url.path == "/v3/opportunities":
        return failure(422, "invalid_profile", "Check skills, USD bounds and preferences.")
    if request.url.path == "/miner/v1/search":
        miner_trace.validation(exc)
        return failure(422, "invalid_request", "Expected a JSON object with one query string.")
    return await request_validation_exception_handler(request, exc)


@app.get("/ready")
async def ready():
    waits = [entry["wait"] for entry in provider.github.quota.status().values()]
    if all(waits):
        return failure(503, "cooldown", "GitHub requests paused.", min(waits))
    return {"status": "degraded" if any(waits) else "ready",
            "providers": ["github", "crossref", "worldbank", "pypi", "wikipedia", "ecb", "usgs",
                          *(["tavily"] if public.tavily else []),
                          "brave" if public.web_key else "gdelt"],
            "version": app.version}


class MinerJSON(JSONResponse):
    """Windows PowerShell 5.1 otherwise falls back to the system code page."""

    def init_headers(self, headers=None):
        super().init_headers(headers)
        self.headers["content-type"] = "application/json; charset=utf-8"


@app.post("/miner/v1/search", response_model=SearchAnswer, response_class=MinerJSON)
async def search(body: SearchRequest):
    """Retrieve cited public facts or a bounded GitHub opportunity review."""
    return await run_search(body)


@app.post("/v3/opportunities")
async def opportunities(body: Profile):
    """Rank evidence-backed public GitHub issues for one developer profile."""
    return await run_search(body)


async def run_search(body):
    slot = advanced.base.slot
    acquired = github = False
    try:
        async with asyncio.timeout(DEADLINE):
            plan = None if isinstance(body, Profile) else route(body.query, web_enabled=public.indexed)
            if plan is not None:
                miner_trace.mark(route=plan.category)
            github = plan is None or plan.category in ("bounty", "developer")
            acquired = slot.acquire(blocking=False)
            if not acquired and not github and public_waiters.acquire(blocking=False):
                try:
                    until = time.monotonic() + 2
                    while not acquired and time.monotonic() < until:
                        await asyncio.sleep(0.025)
                        acquired = slot.acquire(blocking=False)
                finally:
                    public_waiters.release()
            if not acquired:
                return failure(429, "busy", "Another scan is in progress.", 2)
            if plan is None:
                return report(await provider.github.search(body))
            if not github:
                answer = await public.resolve(plan, body.query, provider.github.quota)
            else:
                answer = await provider.search(plan.topic)
            if not answer.sources:
                miner_trace.mark(rejection="no_evidence")
                return MinerJSON({**answer.model_dump(), "error": {"code": "no_evidence",
                                  "message": "No public records could be cited."}}, status_code=404)
            if not answer.direct:
                raise Missing
            return answer
    except tavily.Unavailable as exc:
        if exc.reason == "timeout":
            return failure(504, "timeout", "Search exceeded the time budget.")
        if exc.retry:
            return failure(503, "source_limited", "Search provider unavailable.", exc.retry)
        return failure(502, "source_unavailable", "Search provider unavailable.")
    except Missing:
        return failure(404, "no_evidence", "No matching public record verified.")
    except Busy:
        return failure(429, "busy", "A GitHub worker is active.", 2)
    except Paused as exc:
        return failure(503, "source_limited", "Source requests paused.", exc.seconds)
    except Unsupported as exc:
        response = failure(422, "unsupported_query", str(exc))
        trace = miner_trace.current.get()
        if trace and trace["upstream_attempted"]:
            miner_trace.mark(rejection="ambiguous_evidence")
        return response
    except Limited:
        return failure(503, "github_limited", "Access denied or rate limited.",
                       max(1, provider.retry_after))
    except (TimeoutError, httpx.TimeoutException):
        return failure(504, "timeout", "Search exceeded the time budget.")
    except OSError:
        return failure(503, "local_unavailable", "Local resources unavailable.")
    except (httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError, ArithmeticError,
            RecursionError, IndexError):
        return failure(502, "github_unavailable" if github else "source_unavailable",
                       "Source data unavailable or malformed.")
    finally:
        if acquired:
            slot.release()


app.add_middleware(miner_trace.Trace)
