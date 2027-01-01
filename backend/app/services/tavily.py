"""One basic search per attempt. Reserve even if delivery is uncertain."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import math
import os
import re
import time

import httpx

from .. import miner_trace
from ..integrations.github.quota import retry_seconds
from .search_policy import VOLATILE, window

URL = "https://api.tavily.com/search"
LIMIT = 5
MAX_BYTES = 512 * 1024


class Unavailable(Exception):
    def __init__(self, reason, retry=0):
        self.reason = reason
        self.retry = retry


def limit(name, default):
    value = os.environ.get(name, str(default))
    if not re.fullmatch(r"\d{1,7}", value, re.ASCII):
        raise ValueError(f"Invalid {name}")
    return int(value)


class Budget:
    """Use one namespaced row in the existing SQLite quota table, never store keys."""
    def __init__(self, store, daily=25, monthly=750):
        self.store = store
        self.daily = daily
        self.monthly = monthly

    def reserve(self):
        with self.store.transaction() as db:
            now = datetime.now(timezone.utc)
            midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
            tomorrow = midnight + timedelta(days=1)
            next_month = (midnight.replace(day=1) + timedelta(days=32)).replace(day=1)
            row = db.execute("SELECT data FROM quota WHERE resource='tavily'").fetchone()
            counts = json.loads(row[0]) if row else {}
            if not isinstance(counts, dict):
                raise Unavailable("budget_invalid")
            updated = {}
            for period, cap, reset in ((str(now.date())[:7], self.monthly, next_month),
                                       (str(now.date()), self.daily, tomorrow)):
                used = counts.get(period, 0)
                if type(used) is not int or used < 0:
                    raise Unavailable("budget_invalid")
                if used >= cap:
                    raise Unavailable("budget", math.ceil((reset - now).total_seconds()))
                updated[period] = used + 1
            db.execute("INSERT OR REPLACE INTO quota VALUES('tavily',?)", (json.dumps(updated),))


def payload(query, *, candidate=False):
    body = dict(query=query, topic="general", search_depth="basic", max_results=LIMIT,
                auto_parameters=False, include_raw_content=False, include_answer="basic" if candidate else False,
                include_images=False, include_published_date=True)
    now = datetime.now(timezone.utc)
    hint, start, end = window(query, now)
    if hint:
        if VOLATILE.search(query) and hint == "pd":
            body["max_age_hours"] = 1
        else:
            if hint in ("pd", "pw", "pm", "py"):
                body["time_range"] = {"pd": "day", "pw": "week", "pm": "month", "py": "year"}[hint]
            else:
                # The API describes strict after/before dates. Preserve boundary
                # days here and enforce the exact inclusive UTC interval locally.
                if start.year > 1:
                    body["start_date"] = str(start.date() - timedelta(days=1))
                if end.date() < now.date():
                    body["end_date"] = str(end.date() + timedelta(days=1))
            body["filter_by_published_date"] = True
    return body


def validate(raw, *, candidate=False):
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise ValueError
    rows = data["results"]
    stats = miner_trace.retrieval("tavily")
    stats["results_returned"] = len(rows)
    if len(rows) > LIMIT:
        raise ValueError
    valid = []
    for row in rows:
        if (not isinstance(row, dict) or not isinstance(row.get("url"), str)
                or not isinstance(row.get("content"), str)
                or row.get("title") is not None and not isinstance(row["title"], str)
                or row.get("published_date") is not None and not isinstance(row["published_date"], str)):
            stats["rejected"]["schema"] += 1
            continue
        # Never expose generated prose to the renderer. At most signal an
        # exact source-span match, after discarding provider-supplied flags.
        row.pop("_hint", None)
        hint = data.get("answer")
        if (candidate and isinstance(hint, str) and 8 <= len(hint) <= 300
                and hint in row["content"]):
            row["_hint"] = hint
        valid.append(row)
    if rows and not valid:
        raise ValueError
    return valid


class Client:
    def __init__(self, key, budget, transport=None, *, candidate=False):
        self.candidate = candidate
        self._key = key
        self.budget = budget
        self.transport = transport
        self.paused = 0
        self.slot = asyncio.Semaphore(1)

    @classmethod
    def configured(cls, store):
        key = os.getenv("TAVILY_API_KEY", "").strip()
        if not key:
            return None
        daily = limit("TAVILY_DAILY_LIMIT", 25)
        monthly = limit("TAVILY_MONTHLY_LIMIT", 750)
        if daily and monthly:
            return cls(key, Budget(store, daily, monthly),
                       candidate=os.getenv("TAVILY_BASIC_ANSWER") == "1")

    async def search(self, query):
        try:
            async with asyncio.timeout(10), self.slot:
                wait = self.paused - time.monotonic()
                if wait > 0:
                    raise Unavailable("cooldown", math.ceil(wait))
                async with httpx.AsyncClient(timeout=httpx.Timeout(7, connect=3, pool=1, write=3),
                                             transport=self.transport, trust_env=False,
                                             follow_redirects=False) as client:
                    headers = {"Authorization": "Bearer " + self._key, "Accept-Encoding": "identity"}
                    self.budget.reserve()
                    miner_trace.mark(upstream_attempted=True, tavily_attempted=True)
                    stats = miner_trace.retrieval("tavily")
                    body = payload(query, candidate=self.candidate)
                    async with client.stream("POST", URL, json=body, headers=headers) as response:
                        status = response.status_code
                        stats["http_status"] = status
                        if status != 200:
                            reason = {401: "auth", 403: "auth", 402: "quota", 432: "quota",
                                      433: "quota", 429: "limited", 434: "capacity"}.get(status, "http")
                            retry = min(2**31 - 1, retry_seconds(response.headers.get("retry-after"), time.time()))
                            if reason != "http" or retry:
                                retry = max(1, retry or (3600 if reason in ("auth", "quota") else 60))
                                self.paused = time.monotonic() + retry
                            raise Unavailable(reason, retry)
                        if response.headers.get("content-encoding", "identity").lower() != "identity":
                            raise ValueError
                        raw = bytearray()
                        async for chunk in response.aiter_bytes(32768):
                            if len(raw) + len(chunk) > MAX_BYTES:
                                raise ValueError
                            raw.extend(chunk)
                        rows = validate(raw, candidate=self.candidate)
                        if any(self._key in str(value) for row in rows for value in row.values()):
                            raise ValueError
                        return rows
        except (TimeoutError, httpx.TimeoutException):
            raise Unavailable("timeout") from None
        except httpx.HTTPError:
            raise Unavailable("network") from None
        except (ValueError, TypeError, RecursionError):
            raise Unavailable("malformed") from None
