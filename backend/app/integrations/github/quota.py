"""Shared primary resource accounting and global secondary cooldowns."""
from contextlib import contextmanager
from email.utils import parsedate_to_datetime
import json
from math import ceil
import sqlite3
import time

import requests

from .storage import local_store

MAX_BODY = 4_000_000


def validate_size(headers):
    length = headers.get("content-length", "")
    if ((length.isdigit() and int(length) > MAX_BODY)
            or headers.get("content-encoding", "identity").lower() != "identity"):
        raise ValueError("Unbounded or oversized GitHub response")


def append_chunk(body, chunk):
    if len(chunk) > MAX_BODY - len(body):
        raise ValueError("GitHub response exceeds budget")
    body.extend(chunk)


class Limited(Exception):
    pass


def retry_seconds(value, now):
    if value is None:
        return 0
    try:
        return int(value) if value.isdigit() else ceil(parsedate_to_datetime(value).timestamp() - now)
    except (ValueError, TypeError, OverflowError):
        return 60


class Budget:
    def __init__(self, store=None):
        self.store = store
        self.memory = {}

    @contextmanager
    def state(self):
        if self.store is None:
            yield self.memory
            return
        with self.store.transaction() as db:
            state = {k: json.loads(v) for k, v in db.execute("SELECT resource,data FROM quota")}
            before = json.dumps(state)
            yield state
            if before != json.dumps(state):
                db.executemany("INSERT OR REPLACE INTO quota VALUES(?,?)",
                               [(k, json.dumps(v)) for k, v in state.items()])

    @staticmethod
    def wait(state, resource, now):
        until = max(state.get("pause", 0), state.get(resource, {}).get("until", 0))
        return max(0, ceil(until - now))

    def status(self):
        with self.state() as state:
            now = time.time()
            return {name: {"wait": self.wait(state, name, now),
                           "remaining": row.get("remaining") if row.get("reset", 0) > now else None,
                           "reset": row.get("reset", 0)}
                    for name in ("core", "search") for row in [state.get(name, {})]}

    def reserve(self, resource):
        with self.state() as state:
            now = time.time()
            if self.wait(state, resource, now):
                raise Limited
            row = state.get(resource, {})
            if row.get("reset", 0) > now and row.get("remaining", 0) > 0:
                row["remaining"] -= 1
                if not row["remaining"]:
                    row["until"] = row["reset"] + 1

    def observe(self, resource, response):
        h = response.headers
        denied = response.status_code in (403, 429)
        with self.state() as state:
            now = time.time()
            row = state.setdefault(resource, {})
            remaining = h.get("x-ratelimit-remaining", "")
            reset = h.get("x-ratelimit-reset", "")
            window = int(reset) if reset.isdigit() else 0
            previous = row.get("reset", 0)
            stale = window and (window < previous or window <= now)
            if not stale and remaining.isdigit() and window:
                value = int(remaining)
                if previous == window:
                    value = min(value, row["remaining"])
                row.update(remaining=value, reset=window)
            primary = remaining == "0"
            if primary and not stale:
                row["until"] = max(row.get("until", 0), window + 1 if window else now + 60)
            delay = retry_seconds(h.get("retry-after"), now)
            if denied and not primary:
                state["strikes"] = min(5, state.get("strikes", 0) + 1)
                delay = max(delay, 60 * 2 ** (state["strikes"] - 1))
            elif response.status_code == 200 and not stale and now >= state.get("pause", 0):
                state["strikes"] = 0
            if delay > 0:
                state["pause"] = max(state.get("pause", 0), now + delay)
        if denied:
            raise Limited


class BudgetSession(requests.Session):
    """Keep legacy FastAPI scans on the same budgets as the Miner."""
    def send(self, request, **kwargs):
        budget = Budget(local_store())
        resource = "search" if request.url.startswith("https://api.github.com/search/") else "core"
        try:
            budget.reserve(resource)
            kwargs["stream"] = True
            request.headers["Accept-Encoding"] = "identity"
            with super().send(request, **kwargs) as response:
                budget.observe(resource, response)
                validate_size(response.headers)
                body = bytearray()
                for chunk in response.iter_content(65536):
                    append_chunk(body, chunk)
                response._content = bytes(body)
                response._content_consumed = True
            return response
        except requests.RequestException:
            raise
        except (OSError, sqlite3.Error):
            from .verify import ApiError
            raise ApiError("GitHub budget unavailable") from None
        except Limited:
            from .verify import ApiError
            raise ApiError("GitHub HTTP 429") from None
