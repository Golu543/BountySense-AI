"""Bounded, public-only GitHub reads. One caller at a time via the API gate."""
import asyncio
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from contextlib import nullcontext
from datetime import datetime, timezone
from decimal import Decimal
from itertools import zip_longest
import json
import logging
import re
import time
from time import monotonic as scan_clock

import httpx

from . import availability, boards, offers, provenance, verify
from ...services.opportunities import MODULE_PREFIX, Profile, match, task_hits, language_roles
from .storage import Busy, digest
from .quota import Budget, Limited, append_chunk, validate_size
from ... import miner_trace
from ...services.miner_query import Filters, LANGUAGES
from ...services.rank import evaluate
from ...services.priority import classification, explain

TTL = 120
CHECKS = 4
SCAN_BUDGET = 32  # leave room for persistence and rendering before the API deadline
UPSTREAM = (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError,
            RecursionError, IndexError)


# Passive proof on a fresh, authorized request only. Unknown scopes or
# malformed dates are inconclusive, never a reason to request more access.
KNOWN_SCOPES = frozenset("repo public_repo repo:status repo_deployment repo:invite security_events "
                         "user read:user user:email read:org workflow gist notifications "
                         "read:packages read:project project".split())


def authenticated(response):
    if not response.is_success or "authorization" not in response.request.headers:
        return False
    expiry = response.headers.get("github-authentication-token-expiration")
    if expiry is not None:
        try:
            stamp = datetime.strptime(expiry, "%Y-%m-%d %H:%M:%S UTC")
        except ValueError:
            return False
        return stamp.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc)
    scopes = response.headers.get("x-oauth-scopes", "").split(",")
    return all(scope.strip() in KNOWN_SCOPES for scope in scopes)


def failure_reason(exc):
    return "timeout" if isinstance(exc, (httpx.TimeoutException, TimeoutError)) else "upstream error"


def revision(item):
    # Keep the existing revision guard compatible with cached public issues.
    return datetime.fromisoformat(item["updated_at"]).timestamp(), digest(
        {k: v for k, v in item.items() if k != "actor_key"})

BEGINNER = {"good first issue", "beginner", "beginner friendly", "beginner-friendly", "easy"}
MIRROR = re.compile(
    r"\b(?:repost(?:ed)?|mirrored from|bounty (?:aggregator|roundup|digest|board)|"
    r"original (?:issue|bounty)\s*[:\-]|source issue\s*:)", re.I)


@dataclass
class Sample:
    failures: set = field(default_factory=set)
    limited: bool = False
    page: int = 1
    has_next: bool = False
    next_page: int | None = None
    page_limit: int = 1
    resumable: bool = False
    retryable: int = 0
    terminal_incomplete: int = 0
    oldest: float = field(default_factory=time.time)
    scanned: int = 0
    complete: int = 0
    pending: int = 0
    partial: bool = False
    rejected: Counter = field(default_factory=Counter)
    classes: Counter = field(default_factory=Counter)
    matches: list = field(default_factory=list)
    examples: list = field(default_factory=list)
    held: list = field(default_factory=list)
    repositories: int = 0
    incomplete: int = 0
    limit: int = 10
    board: list = field(default_factory=list)

    @property
    def timestamp(self):
        return datetime.fromtimestamp(self.oldest, timezone.utc).isoformat(timespec="seconds")

    def expire(self):
        """The oldest search or timeline page expired while the scan was running."""
        self.partial = True
        self.failures.add("expired evidence")
        self.next_page = None
        self.board.clear()
        for entry in self.held:
            entry.pop("board_advertisement", None)
        self.terminal_incomplete += self.complete
        self.incomplete += self.complete
        self.complete = 0
        self.rejected["expired_evidence"] += len(self.matches)
        for entry in self.matches + self.held:
            if "coverage_complete" in entry and entry["coverage_complete"]:
                entry.update(coverage_complete=False, last_verified_at=None,
                             availability="insufficient_evidence", priority_score=None,
                             breakdown={}, next_action="Refresh expired evidence.")
                entry["risk_factors"].append("expired evidence")
                if not entry["reason"]:
                    entry["reason"] = "expired_evidence"
                    self.held.append(entry)
        self.classes.clear()
        self.classes.update(entry["availability"] for entry in self.held)
        self.matches.clear()

    def reject(self, reason, item, row=None):
        self.rejected[reason] += 1
        self.classes[classification(reason, row)] += 1
        if len(self.examples) < 2 or row is not None:
            amounts = sorted({a for e in row["evidence"] for a in e["amounts"]}) if row else []
            example = (reason, item["html_url"], amounts[:3])
            if amounts:
                self.examples.insert(0, example)
            else:
                self.examples.append(example)
            del self.examples[2:]


# Bound a single issue revision even if GitHub repeatedly returns a next link.
MAX_TIMELINE_PAGES = 20
MAX_REPLAYS = 2


def timeline_step(item, cached_row, checkpoint, incoming, more, diagnostics=None):
    """Resume pagination, or start a clean replay after an inconsistent last page."""
    page, previous = checkpoint or (1, [])
    retries = cached_row.get("replays", 0) if cached_row else 0
    required = set(cached_row.get("previous_evidence", ())) if cached_row else set()
    fresh = public_events(incoming)
    try:
        events = merge_events(previous if page > 1 else [], fresh)
    except ValueError:
        # An edited comment or contradictory PR state cannot form a complete view.
        row = offers.audit(item, previous, False, 0, 100000)
        row["recovery"] = "conflict"
        return row, None, previous

    problems = []
    if not more:
        if sum(e["event"] == "commented" for e in events) != item["comments"]:
            problems.append("comment_mismatch")
        if any(e["event"] == "unknown_pr" for e in events):
            problems.append("unknown_pr")
        # A replay may add missing events, but must not erase adverse evidence.
        if required and not required.issubset(digest(e) for e in events):
            problems.append("missing_prior_evidence")
        if diagnostics is not None:
            diagnostics.update(problems)
    consistent = not problems
    row = offers.audit(item, events, not more and consistent, 0, 100000)
    terminal = (row["status"] in ("expired_or_withdrawn", "check_negative_signal")
                and not row.get("claim_seen"))
    if row["timeline_complete"]:
        return row, None, events
    if terminal or (more and page >= MAX_TIMELINE_PAGES):
        row["recovery"] = "excluded" if terminal else "page_limit"
        return row, None, events
    if more:
        next_page = page + 1
        row["recovery"] = "continuing"
    elif retries < MAX_REPLAYS:
        retries += 1
        next_page = 1
        required.update(digest(e) for e in events if e["event"] != "unknown_pr")
        row["recovery"] = "retrying"
    else:
        row["recovery"] = "exhausted"
        return row, None, events
    row.update(replays=retries, previous_evidence=sorted(required))
    return row, (next_page, events), events


class GitHub:
    def __init__(self, transport=None, *, checks=CHECKS, pages=2, diversify=False,
                 store=None, ttl=None, token=None):
        if ttl is not None and not 1 <= ttl <= 3600:
            raise ValueError("Invalid TTL")
        self.store, self.ttl, self.token = store, ttl, token
        self.quota = Budget(store)
        self.stats = Counter()
        self.auth = "unverified" if token else "anonymous"
        self.timeline = Counter()
        self.progress = {}
        self.latest = {}
        self.timelines = {}
        if not 1 <= checks <= 10 or not 1 <= pages <= 3:
            raise ValueError("Invalid GitHub budget")
        self.checks, self.pages, self.diversify = checks, pages, diversify
        self.cursors = OrderedDict()
        self._scanning = asyncio.Lock()
        self.retry_budget = 0
        self.transport = transport
        self.cache = OrderedDict()

    @property
    def retry_after(self):
        return max(v["wait"] for v in self.quota.status().values())

    def cached(self, key, sample):
        entry = self.cache.get(key)
        if not entry and self.store:
            entry = self.store.get(key, self.ttl or TTL)
            if entry:
                self.cache[key] = entry
        if entry and 0 <= time.time() - entry[0] < (self.ttl or TTL):
            self.stats["hits"] += 1
            sample.oldest = min(sample.oldest, entry[0])
            self.cache.move_to_end(key)
            return entry[1]
        self.stats["misses"] += 1
        return None

    def save(self, key, value, fetched=None, issue=None):
        stamp = fetched if fetched is not None else time.time()
        self.cache[key] = stamp, value
        self.cache.move_to_end(key)
        if self.store:
            self.store.put(key, stamp, value, issue)
        if len(self.cache) > 160:
            self.cache.popitem(last=False)

    def current(self, items, sample):
        versions = {}
        for item in items:
            issue = item["id"]
            stamp, fingerprint = revision(item)
            old = versions.get(issue, self.latest.get(issue))
            if old and stamp < old[0]:
                versions[issue] = old
            elif old and stamp == old[0] and fingerprint != old[1]:
                versions[issue] = stamp, ""
            else:
                versions[issue] = stamp, fingerprint
        if self.store:
            versions = self.store.revisions(versions)
        else:
            self.latest.update(versions)
        selected = {}
        stale = set()
        for item in items:
            if revision(item) == versions[item["id"]]:
                selected[item["id"]] = item
            else:
                stale.add(item["id"])
                sample.partial = True
                sample.failures.add("stale or conflicting revision")
        if stale:
            keys = [key for key, (_, entry) in self.cache.items()
                    if key.startswith("search91:") and any(i["id"] in stale for i in entry[0])]
            for key in keys:
                del self.cache[key]
            if self.store:
                self.store.discard(keys)
        return list(selected.values())

    async def read(self, client, url, **params):
        remaining = self.deadline - scan_clock()
        if remaining <= 0:
            raise httpx.ReadTimeout("Scan budget exhausted")
        try:
            async with asyncio.timeout(remaining):
                return await self.fetch(client, url, **params)
        except TimeoutError:
            raise httpx.ReadTimeout("Scan budget exhausted") from None

    def confirm_timeline(self, item, events):
        # Compare only within this issue revision. A newer revision resets the guard.
        token = digest(legacy_events(events)) + ":" + digest(events)
        if self.store:
            return self.store.confirm_timeline(item["id"], token)
        key = item["id"], revision(item)
        if self.timelines.setdefault(key, token) != token:
            self.timelines[key] = ""
            return False
        return True

    async def fetch(self, client, url, **params):
        resource = "search" if url == verify.API else "core"
        while True:
            try:
                self.quota.reserve(resource)
                self.stats[resource + "_calls"] += 1
                miner_trace.mark(upstream_attempted=True)
                async with client.stream("GET", url, params=params,
                                         headers={"Accept-Encoding": "identity"}) as response:
                    if self.token and response.status_code == 401:
                        self.auth = "rejected"
                    elif self.token and self.auth != "rejected" and authenticated(response):
                        self.auth = "verified"
                    if response.is_error:
                        self.stats[f"http_{response.status_code}"] += 1
                    if response.status_code in (403, 429):
                        self.stats["denials"] += 1
                    self.quota.observe(resource, response)
                    if (response.status_code not in (502, 503, 504) or not self.retry_budget
                            or "retry-after" in response.headers):
                        response.raise_for_status()
                        validate_size(response.headers)
                        raw = bytearray()
                        async for chunk in response.aiter_bytes(65536):
                            append_chunk(raw, chunk)
                        return json.loads(raw), "next" in response.links
            except Limited:
                self.stats["limited"] += 1
                raise
            self.stats["retries"] += 1
            self.retry_budget -= 1
            await asyncio.sleep(0.5)

    async def discover(self, client, filters, sample):
        return await self.streams(client, self.queries(filters), sample)

    def queries(self, filters):
        if isinstance(filters, Profile):
            return filters.queries()
        suffix = " is:public"
        if filters.window:
            suffix += " created:>=" + filters.since(datetime.now(timezone.utc)).date().isoformat()
        if filters.language:
            suffix += " language:" + filters.language
        if filters.skill:
            suffix += f' "{filters.skill}" in:title,body'
        terms = ["label:bounty", "bounty in:title"]
        if filters.skill:
            terms[1] = "bounty"
        if filters.beginner:
            terms.append('label:"good first issue"')
        elif self.diversify:
            terms.append('reward "USD" no:assignee' if filters.skill else 'reward "USD" in:title,body no:assignee')
        return [f"is:issue is:open {term}{suffix}" for term in terms]

    async def streams(self, client, queries, sample):
        streams = []
        error = None
        for query in queries:
            key = "search91:" + digest((query, sample.page))
            result = self.cached(key, sample)
            if result is None:
                try:
                    data, more = await self.read(client, verify.API, q=query, per_page=30,
                                                 sort="created" if "no:assignee" in query else "updated",
                                                 order="desc", page=sample.page)
                    items = data["items"]
                    if (not isinstance(items, list) or len(items) > 30
                            or type(data["incomplete_results"]) is not bool
                            or type(data["total_count"]) is not int or data["total_count"] < len(items)):
                        raise ValueError
                    items = [public_issue(item) for item in items]
                except Limited:
                    sample.partial = sample.limited = True
                    continue
                except UPSTREAM as exc:
                    if not streams:
                        raise
                    sample.partial = True
                    sample.failures.add(failure_reason(exc))
                    error = exc
                    continue
                result = items, more or data["total_count"] > 30 * sample.page, data["incomplete_results"]
                if not data["incomplete_results"]:
                    self.save(key, result)
            items, more, incomplete = result
            if incomplete:
                sample.failures.add("incomplete GitHub search")
            sample.has_next |= more
            sample.partial |= more or incomplete or sample.page > 1
            streams.append(items)
        if not streams:
            if error:
                raise error
            raise Limited
        merged = [item for group in zip_longest(*streams) for item in group if item is not None]
        return self.current(merged, sample)

    async def search(self, filters: Filters):
        if self._scanning.locked():
            raise Busy
        async with self._scanning:
            before = self.stats.copy()
            self.timeline.clear()
            self.auth = "unverified" if self.token else "anonymous"
            result = None
            try:
                result = await self._search(filters)
                return result
            except (TimeoutError, httpx.TimeoutException):
                self.stats["scan_timeout"] += 1
                raise
            finally:
                self.log_scan(before, result)

    def log_scan(self, before, result):
        # Only internal counters and bounded state. Never serialize upstream data,
        # identifiers, query text, headers, exception messages or sample examples.
        logger = logging.getLogger("uvicorn.error")
        if not logger.isEnabledFor(logging.INFO):
            return
        try:
            record = dict(token_configured=bool(self.token), auth=self.auth,
                          checks=self.checks, seconds=SCAN_BUDGET, pages=self.pages,
                          counters=self.stats - before, timeline=self.timeline,
                          failed=result is None, quota=self.quota.status())
            if result is not None:
                record.update(complete=result.complete, pending=result.pending,
                              retryable=result.retryable, terminal=result.terminal_incomplete,
                              incomplete=result.retryable + result.terminal_incomplete, limited=result.limited,
                              partial=result.partial, rejected=result.rejected)
            logger.info("github_scan %s", json.dumps(record))
        except Exception:
            # A busy quota store must never replace the scan result or error.
            logger.warning("github_scan diagnostics unavailable")

    async def _search(self, filters):
        self.deadline = scan_clock() + SCAN_BUDGET
        with self.store.scan() if self.store else nullcontext():
            cursor_key = "cursor145:" + digest((filters, self.diversify, self.pages))
            if self.store:
                self.cache.clear()
                saved = self.store.get(cursor_key, self.ttl or TTL)
                self.cursors.clear()
                if saved:
                    started, (page, seen) = saved
                    self.cursors[filters] = page, started, set(map(tuple, seen))
            async with asyncio.timeout(40):
                result = await self._scan(filters)
            if self.store and filters in self.cursors:
                page, started, seen = self.cursors[filters]
                self.store.put(cursor_key, started, (page, sorted(seen)))
            if not 0 <= time.time() - result.oldest < (self.ttl or TTL):
                result.expire()
            self.progress = {k: getattr(result, k) for k in
                             ("page", "scanned", "complete", "pending", "partial", "limited")}
            self.progress["oldest"] = result.timestamp
            return result

    async def board_lookup(self, client, items, filters, sample, context=()):
        if filters.skill or filters.low_competition or filters.beginner:
            return
        repo = boards.referenced(items) or boards.referenced(context)
        if not repo:
            return
        key = "board111:" + digest(repo)
        entries = self.cached(key, sample)
        if entries is None:
            url = f"https://api.github.com/repos/{repo}/contents/BOUNTIES.md"
            try:
                data, _ = await self.read(client, url)
                entries = boards.listings(data, repo)
            except Limited:
                sample.limited = sample.partial = True
                return
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 404:
                    sample.partial = True
                    return
                entries = {}
            except UPSTREAM as exc:
                sample.partial = True
                sample.failures.add(failure_reason(exc))
                return
            self.save(key, entries)
        sample.board = list(boards.evidence(repo, items, entries, filters))[:3]
        # Context for a held issue never enters the filtered board leads.
        reviewed = {item["html_url"] for item in context}
        for row in sample.held:
            title = boards.TITLE.fullmatch(row["title"])
            if title and row["repository"] == repo and row["url"] in reviewed:
                listing = entries.get(title[1].lower())
                if listing:
                    row["board_advertisement"] = dict(amount=listing[0], unit="$", source=listing[1],
                                                      settlement_mentions=listing[3])

    async def _scan(self, filters):
        self.retry_budget = 1
        page, started, seen = self.cursors.get(filters, (1, time.time(), set()))
        if not 0 <= time.time() - started < (self.ttl or TTL):
            page, started, seen = 1, time.time(), set()
        sample = Sample(page=page, page_limit=self.pages)
        error = None
        reviewed = 0
        board_candidates = []
        board_context = []
        async with httpx.AsyncClient(transport=self.transport, timeout=httpx.Timeout(8, connect=4),
                                     headers={"User-Agent": "BountySense-Miner",
                                              "Accept": "application/vnd.github+json"}) as client:
            if self.token:
                client.headers["Authorization"] = "Bearer " + self.token
            items = [item for item in await self.discover(client, filters, sample)
                     if (item["id"], item["updated_at"]) not in seen]
            if isinstance(filters, Filters) and filters.window:
                now = datetime.now(timezone.utc)
                items = [row for row in items if created_in_window(row, filters.since(now), now)]
            sample.scanned = len(items)
            items = list(provenance.announcements(items, sample))
            profile = filters if isinstance(filters, Profile) else None
            if profile:
                sample.limit = profile.limit
                sample.repositories = len({verify.ISSUE.fullmatch(i["html_url"])[1].lower() for i in items})
                queue = profile_queue(items, profile, sample)
            else:
                queue = candidates(items, filters, sample)
            # Keep a per-page turn across restarts. A long or failing first
            # timeline cannot spend every subsequent scan's entire budget.
            turn = "turn145:" + digest((filters, sample.page))
            # New settlement markers retain comments formerly omitted from cache.
            ready, waiting = [], []
            for score, repo, item in queue:
                key = "issue1411:" + digest((item["id"], revision(item)))
                cached = self.cached(key, sample)
                entry = (item, key, cached)
                if cached and not cached[1]:
                    # Keep the original evidence timestamp and revision protections.
                    # Re-evaluate completed cached evidence under current payment rules.
                    row, _, events = cached
                    if row["timeline_complete"] and row["status"] != "conflicting_timeline":
                        entry = (item, key, (offers.audit(item, events, True, 0, 100000), None, events))
                    ready.append(entry)
                else:
                    waiting.append((score, repo, entry))
            work = interleave(waiting)
            if len(work) > 1:
                saved = self.cached(turn, Sample())
                pivot = next((i for i, entry in enumerate(work) if entry[0]["id"] == saved), 0)
                work = work[pivot:] + work[:pivot]
            budget = self.checks
            for position, (item, key, cached) in enumerate(work + ready):
                row, checkpoint, events = cached or (None, None, [])
                if row is None and not budget:
                    sample.pending += 1
                    continue
                if budget and (row is None or checkpoint):
                    budget -= 1
                    if not budget and len(work) > 1:
                        self.save(turn, work[(position + 1) % len(work)][0]["id"])
                    repo, number = verify.ISSUE.fullmatch(item["html_url"]).groups()
                    url = f"https://api.github.com/repos/{repo}/issues/{number}/timeline"
                    page = checkpoint[0] if checkpoint else 1
                    try:
                        self.stats["checks_used"] += 1
                        incoming, more = await self.read(client, url, per_page=100, page=page)
                        row, checkpoint, events = timeline_step(
                            item, row, checkpoint, incoming, more, self.timeline)
                        self.timeline[row.get("recovery", "complete")] += 1
                    except Limited:
                        self.timeline["limited"] += 1
                        sample.partial = sample.limited = True
                        sample.pending += 1
                        budget = 0
                        continue
                    except UPSTREAM as exc:
                        category = failure_reason(exc) if isinstance(exc, httpx.HTTPError) else "invalid_response"
                        self.timeline[category] += 1
                        sample.partial = True
                        sample.pending += 1
                        sample.failures.add(failure_reason(exc))
                        error = exc
                        continue
                    if (row["timeline_complete"] or row.get("recovery") == "excluded") and not self.confirm_timeline(item, events):
                        self.timeline["revision_conflict"] += 1
                        row["status"] = "conflicting_timeline"
                        sample.partial = True
                        sample.failures.add("conflicting timeline")
                    fetched = self.cache[key][0] if cached else None
                    self.stats["verified"] += int(row["timeline_complete"])
                    self.stats["incomplete_pages"] += int(not row["timeline_complete"])
                    self.stats["timeline_pages"] += 1
                    self.save(key, (row, checkpoint, events if not checkpoint else []), fetched, item["id"])
                reviewed += 1
                if row["status"] == "conflicting_timeline":
                    sample.failures.add("conflicting timeline")
                    sample.partial = True
                sample.resumable |= bool(checkpoint)
                if checkpoint:
                    sample.retryable += 1
                elif not row["timeline_complete"] or row["status"] == "conflicting_timeline":
                    sample.terminal_incomplete += 1
                verified = row["timeline_complete"] and row["status"] != "conflicting_timeline"
                sample.complete += int(verified)
                sample.partial |= not row["timeline_complete"]
                if profile:
                    sample.incomplete += int(not verified)
                    result = availability.assess(item, checkpoint[1] if checkpoint else events, row,
                                                 profile, self.cache[key][0])
                    if not verified:
                        result["recovery"] = row.get("recovery", "conflict")
                    sample.classes[result["availability"]] += 1
                    if result["reason"]:
                        sample.rejected[result["reason"]] += 1
                        sample.held.append(result)
                        if verified and "bounties.md" in (item["body"] or "").lower():
                            board_context.append(item)
                    else:
                        sample.matches.append(result)
                    if (result["reason"] in (None, "unclear_or_conflicting", "missing_citation")
                            and not result["competition"]["unique_contributors"]
                            and boards.reviewable(item, row, profile.bounds())):
                        amounts = {Decimal(a) for e in row["evidence"] for a in e["amounts"]}
                        board_candidates.append(dict(item, reviewed_amounts=amounts))
                    continue
                row, restriction, state, activity, _, _, _ = availability.decision(
                    item, checkpoint[1] if checkpoint else events, row)
                reason, lead = evaluate(row, [filters.language or "", filters.skill or ""],
                                        filters.minimum, filters.maximum)
                if not (restriction or state) and boards.reviewable(item, row, filters):
                    amounts = {Decimal(a) for e in row["evidence"] for a in e["amounts"]}
                    board_candidates.append(dict(item, reviewed_amounts=amounts))
                if lead and row.get("uncertain_unit"):
                    reason, lead = "ambiguous_reward_unit", None
                if lead and restriction:
                    reason, lead = restriction, None
                if lead and state and state not in ("claimed", "proposal_pending", "competing_pr"):
                    reason, lead = state, None
                if lead and filters.low_competition and (state or activity["interest_signals"]):
                    reason, lead = "competition_seen", None
                if lead:
                    if state:
                        # Retain historical activity observations for scanner consumers.
                        # Telegraph renders these separately without a rank.
                        lead["held_for"] = state
                        lead["priority"] = 0
                        sample.matches.append(lead)
                        continue
                    explain(lead, item, filters, evidence=row["evidence"])
                    sample.classes["explicit reward evidence"] += 1
                    if lead["high_competition"]:
                        sample.classes["high competition"] += 1
                    sample.matches.append(lead)
                else:
                    sample.reject(reason, item, row)
            if error and not reviewed:
                raise error
            if self.diversify and not sample.limited:
                await self.board_lookup(client, board_candidates, profile.bounds() if profile else filters,
                                        sample, board_context)
        sample.partial |= bool(sample.pending)
        if sample.has_next and sample.page < self.pages and not (sample.pending or sample.resumable or sample.limited or sample.failures):
            seen = seen | {(item["id"], item["updated_at"]) for item in items}
            sample.next_page = sample.page + 1
            self.cursors[filters] = sample.next_page, started, seen
            self.cursors.move_to_end(filters)
            if len(self.cursors) > 32:
                self.cursors.popitem(last=False)
        if not profile:
            sample.matches.sort(key=lambda lead: (-lead["priority"], lead["url"]))
        return sample


def author(record):
    user = record.get("user") or {}
    return {"type": user.get("type"), "login": bool(user.get("login"))}


def validate_metadata(record):
    if record.get("created_at") is not None and datetime.fromisoformat(record["created_at"]).tzinfo is None:
        raise ValueError
    if record.get("author_association") is not None and not isinstance(record["author_association"], str):
        raise ValueError
    if record.get("html_url") is not None and not isinstance(record["html_url"], str):
        raise ValueError


def created_in_window(row, start, now):
    try:
        return start <= datetime.fromisoformat(row["created_at"]) <= now
    except (KeyError, TypeError, ValueError):
        return False


def public_issue(item):
    """Keep only public fields consumed by the evidence and scoring code."""
    validate_metadata(item)
    match = verify.ISSUE.fullmatch(item["html_url"])
    if (not match or any(p in (".", "..") for p in match[1].split("/"))
            or type(item["id"]) is not int or type(item["comments"]) is not int
            or item["id"] <= 0 or item["comments"] < 0 or not item["title"].strip()
            or (item["body"] is not None and not isinstance(item["body"], str))
            or not isinstance(item["assignees"], list) or not isinstance(item["labels"], list)
            or any(not isinstance(label["name"], str) for label in item["labels"])
            or item.get("private") or (item.get("repository") or {}).get("private")
            or item["state"] not in ("open", "closed")
            or datetime.fromisoformat(item["updated_at"]).tzinfo is None):
        raise ValueError
    fields = ("id", "title", "body", "comments", "html_url", "state", "author_association",
              "created_at", "updated_at")
    row = {key: item.get(key) for key in fields}
    row["actor_key"] = availability.identity((item.get("user") or {}).get("login"))
    row.update(user=author(item), labels=[{"name": label["name"]} for label in item["labels"]],
               assignees=[True] if item["assignees"] else [])
    if "pull_request" in item:
        row["pull_request"] = True
    return row


def merge_events(previous, incoming):
    unique = {}
    for event in previous + incoming:
        if event["event"] == "commented":
            key = event["id"]
            if key in unique and unique[key] != event:
                raise ValueError("Timeline changed during pagination")
        elif event["event"] == "cross-referenced":
            key = event["source"]["issue"]["html_url"]
            if key in unique and unique[key]["source"] != event["source"]:
                raise ValueError("Conflicting PR states")
        else:
            key = event["event"], event["id"]
        unique[key] = event
    return list(unique.values())


def public_events(events):
    if not isinstance(events, list) or len(events) > 100:
        raise ValueError
    retained = []
    for event in events:
        if not isinstance(event["event"], str):
            raise ValueError
        if event["event"] == "commented" and (
                type(event["id"]) is not int or not isinstance(event["body"], str)):
            raise ValueError
        if event["event"] == "commented":
            validate_metadata(event)
            keep = ("event", "id", "body", "author_association", "html_url", "created_at")
            record = dict({k: event.get(k) for k in keep}, user=author(event),
                          actor_key=availability.identity((event.get("user") or {}).get("login")))
            if not any(p.search(record["body"]) for p in availability.ACTIVITY):
                offers.checkpoint_comment(record)
            retained.append(record)
        elif event["event"] in ("closed", "reopened", "assigned", "unassigned"):
            if type(event["id"]) is not int:
                raise ValueError
            change = {"event": event["event"], "id": event["id"]}
            if event["event"] in ("assigned", "unassigned") and event.get("assignee"):
                change["assignee_key"] = availability.identity(event["assignee"].get("login"))
            retained.append(change)
        elif event["event"] == "cross-referenced":
            issue = (event.get("source") or {}).get("issue") or {}
            link = issue.get("html_url") or ""
            if verify.PR.fullmatch(link) and issue.get("state") in ("open", "closed"):
                user = issue.get("user") or {}
                retained.append({"event": "cross-referenced", "bot": user.get("type") == "Bot",
                                 "actor_key": availability.identity(user.get("login")),
                                 "source": {"issue": {
                    "html_url": issue["html_url"], "state": issue.get("state")}}})
            elif "pull_request" in issue or not verify.ISSUE.fullmatch(link):
                retained.append({"event": "unknown_pr", "id": 0})
    return retained


def priority_offer(item, row, filters):
    """Order the queue only. A complete timeline is still required for ranking."""
    if (not offers.trusted(item) or row["status"] != "incomplete"
            or row.get("uncertain_unit") or row.get("claim_seen")):
        return False
    amounts = {Decimal(a) for entry in row["evidence"] if entry["kind"] == "repo_role_amount"
               for a in entry["amounts"]}
    if len(amounts) != 1 or not filters.minimum <= next(iter(amounts)) <= filters.maximum:
        return False
    restriction, _ = availability.terms(item, [], row, datetime.now(timezone.utc))
    return not restriction


def candidates(items, filters, sample):
    # Interleave repositories, prioritizing explicit repository statements.
    eligible = []
    for item in items:
        row = offers.audit(item, [], False, filters.minimum, filters.maximum)
        text = item["title"] + "\n" + (item.get("body") or "")
        labels = {label["name"].lower() for label in item["labels"]}
        languages = labels.intersection(LANGUAGES) | boards.task_languages(text)
        if MIRROR.search(text):
            sample.reject("possible_repost", item)
        elif reason := noise(item, row, text):
            sample.reject(reason, item)
        elif filters.language and (filters.language in language_roles(text)["related_skills"]
                                   or languages and filters.language not in languages):
            sample.reject("task_language_mismatch", item)
        elif row.get("uncertain_unit"):
            sample.reject("ambiguous_reward_unit", item, row)
        elif row["status"] != "incomplete" and not row.get("provenance_hold"):
            sample.reject(row["status"], item)
        elif (filters.language and filters.language in LANGUAGES
              and (re.search(r"\b" + re.escape(filters.language) + r"\b", text, re.I)
                   or any(MODULE_PREFIX.match(line) for line in text.replace("**", "").splitlines()))
              and not task_hits(text, [filters.language])):
            sample.reject("task_language_mismatch", item)
        elif filters.skill and not task_hits(text, [filters.skill]):
            sample.reject("skill_missing", item)
        elif filters.beginner and not labels.intersection(BEGINNER):
            sample.reject("beginner_label_missing", item)
        else:
            strong = priority_offer(item, row, filters)
            score = (strong, item["comments"] < 100, bool(row["evidence"]), -item["comments"])
            eligible.append((score, row["repo"].lower(), item))
    return eligible


def interleave(eligible):
    """Round-robin repositories separately within each evidence tier."""
    tiers = {}
    for score, repo, entry in sorted(eligible, key=lambda e: e[0], reverse=True):
        tiers.setdefault(score[0], {}).setdefault(repo, []).append(entry)
    return [entry for groups in tiers.values()
            for batch in zip_longest(*groups.values()) for entry in batch if entry]


def legacy_events(events):
    """Comparable fingerprint for databases populated before activity tracking."""
    kept = []
    for e in events:
        if e["event"] == "commented":
            record = dict(e)
            record.pop("actor_key", None)
            kept.append(offers.checkpoint_comment(record))
        elif e["event"] == "cross-referenced":
            kept.append({"event": e["event"], "source": e["source"]})
    return kept


REPORT = re.compile(r"(?i)\b(?:daily (?:digest|report|roundup)|weekly (?:report|digest)|"
                    r"resource suggestion|automated report|security advisory|bounty roundup)\b")
DECOY = re.compile(r"(?i)\b(?:system-prompt-audit|decoy-bot-simulation|synthetic bounty fixture)\b")


AUTOMATION = re.compile(
    r"(?i)^\s*(?:\[renovate\]\s*)?(?:(?:weekly |daily )?dependency (?:dashboard|report)|"
    r"automated report|(?:weekly|daily) (?:digest|report|roundup))"
    r"(?:\s*[-:]\s*\d{4}-\d\d-\d\d)?\s*$")


def noise(item, row, text):
    """Skip identifiable noise, preserving possible maintainer follow-ups."""
    if row.get("provenance_hold") and (not item["comments"] or row["provenance_hold"] == "generated_or_syndicated"):
        return row["provenance_hold"]
    if DECOY.search(text):
        return "synthetic_or_decoy"
    if row["reason"] == "unpaid_signal" or re.search(
            r"(?im)^\s*bounty policy:\s*not funded\b", text.replace("**", "")):
        return "unpaid_signal"
    if not item["comments"] and not offers.trusted(item):
        if row["reason"] == "proposal_or_claim" or re.search(
                r"(?i)\b(?:consider (?:it )?for|requesting|proposing) (?:a |the )?.{0,30}bounty\b", text):
            return "proposal_or_claim"
    signal = row["evidence"] or verify.PRICE.search(text) or any(
        label["name"].lower() in {"bounty", "reward"} for label in item["labels"])
    if (not signal and AUTOMATION.search(item["title"])
            and (item["user"]["type"] == "Bot" or not item["comments"])):
        return "report_or_promotion"
    if not signal and REPORT.search(item["title"]) and not offers.trusted(item) and not item["comments"]:
        return "report_or_promotion"
    return None


def profile_queue(items, profile, sample):
    eligible = []
    bounds = profile.bounds()
    for item in items:
        hits, difficulty = match(item, profile)
        row = offers.audit(item, [], False, 0, 100000)
        text = item["title"] + "\n" + (item["body"] or "")
        if MIRROR.search(text) or row["reason"] in ("possible_repost", "not_open_issue"):
            sample.reject("possible_repost" if MIRROR.search(text) else row["reason"], item)
        elif reason := noise(item, row, text):
            sample.reject(reason, item)
        elif not hits:
            related = language_roles(text)["related_skills"]
            sample.reject("source_language_only" if set(related).intersection(profile.skills)
                          else "skill_mismatch", item)
        elif profile.difficulty == "beginner" and difficulty != "beginner":
            sample.reject("beginner_label_missing", item)
        elif item["assignees"]:
            result = availability.assess(item, [], row, profile, sample.oldest)
            result.update(availability="assigned", reason="assigned")
            sample.held.append(result)
            sample.classes["assigned"] += 1
            sample.rejected["assigned"] += 1
        else:
            explicit = priority_offer(item, row, bounds)
            plausible = not row.get("uncertain_unit") and not row.get("claim_seen")
            eligible.append(((explicit, plausible, offers.trusted(item),
                              bool(item["comments"]), bool(row["evidence"]), len(hits), -item["comments"]),
                             row["repo"].lower(), item))
    return eligible
