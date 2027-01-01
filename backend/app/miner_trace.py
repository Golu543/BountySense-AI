"""Allowlisted Miner request metadata. No client-supplied strings in logs."""
from collections import Counter
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import time
from uuid import uuid4

from starlette.datastructures import MutableHeaders

current = ContextVar("miner_trace", default=None)
logger = logging.getLogger("uvicorn.error")


def mark(**fields):
    trace = current.get()
    if trace is not None:
        trace.update(fields)


def retrieval(provider):
    """Per-request counters only. Provider and rejection labels are internal constants."""
    trace = current.get()
    records = trace.setdefault("retrieval", {}) if trace is not None else {}
    if provider not in records:
        records[provider] = dict(http_status=None, results_returned=0, results_normalized=0,
                                 candidate_sentences=0, rejected=Counter(), details=Counter(),
                                 evidence_accepted=0)
    return records[provider]


def validation(exc):
    fields = set()
    for error in exc.errors():
        loc = error.get("loc", ())
        # Even an extra field name can contain private input.
        fields.add("query" if loc == ("body", "query") else
                   "extra" if error["type"] == "extra_forbidden" else "body")
    mark(validation_fields=sorted(fields))


class Trace:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or scope["method"] != "POST"
                or scope["path"] not in ("/miner/v1/search", "/api/miner/v1/search")):
            return await self.app(scope, receive, send)
        trace = dict(timestamp=datetime.now(timezone.utc).isoformat(), endpoint=scope["path"],
                     route=None, provider=None, validation_fields=[], rejection=None, upstream_attempted=False,
                     status=500, request_id=uuid4().hex)
        token = current.set(trace)
        start = time.perf_counter()

        async def capture(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                trace["status"] = message["status"]
                headers["x-request-id"] = trace["request_id"]
                # A successful fallback can otherwise hide a paid-provider stop condition.
                if trace.get("tavily_status") in {"auth", "quota", "limited", "cooldown",
                                                 "budget", "budget_invalid", "capacity"}:
                    headers["x-search-limited"] = "1"
            await send(message)

        try:
            await self.app(scope, receive, capture)
        finally:
            current.reset(token)
            if trace["status"] >= 400 and not trace["rejection"]:
                trace["rejection"] = "internal" if trace["status"] >= 500 else "request"
            for stats in trace.get("retrieval", {}).values():
                if not stats["details"]:
                    del stats["details"]
            trace["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
            logger.info("miner_request %s", json.dumps(trace, separators=(",", ":")))
