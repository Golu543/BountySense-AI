"""Narrow public lookups. Never send arbitrary requests or raw prompts upstream."""
import asyncio
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import math
import re
import time
from urllib.parse import quote

import httpx

from .miner_query import Unsupported, TARGET, parse
from .. import miner_trace
from . import rates, recent, reference, web
from .telegraph import SearchAnswer, plain_brief

BANK = "https://api.worldbank.org/v2/country"
PYPI = "https://pypi.org/pypi/"
WORKS = "https://api.crossref.org/works"
PACKAGE = r"([a-z0-9](?:[a-z0-9._-]{0,60}[a-z0-9])?)"
PRIVATE = re.compile(r"(?i)\b(?:password|secret|bearer|api key|credentials?|token)\b|"
                     r"(?:gh[pousr]_|github_pat_|sk-|AKIA)|[a-z0-9]{30,}")


@dataclass(frozen=True)
class Route:
    category: str
    topic: str
    intent: str = "overview"


def route(query, *, web_enabled=False):
    query = " ".join(query.split()).rstrip("?.!")
    query = re.sub(r"^(?:please |(?:can|could|would) you (?:please )?)", "", query, flags=re.I)
    query = re.sub(r"^(?:show|give|tell) me (?!about )(?:the )?", "", query, flags=re.I)
    query = re.sub(r"^(?:the )?capital of ", "capital of ", query, flags=re.I)
    query = re.sub(r"^list the ", "list ", query, flags=re.I)
    query = re.sub(r"^which region is ", "what region is ", query, flags=re.I)
    query = re.sub(r"^(what is the )?most recent release ", "latest release ", query, flags=re.I)
    query = re.sub(r"^which version of ([a-z0-9._-]+) is (?:the )?latest on pypi$",
                   r"latest pypi version of \1", query, flags=re.I)
    text = query.lower()
    if TARGET.search(text):
        parse(query)
        return Route("bounty" if re.search(r"\bbount", text) else "developer", query)
    if PRIVATE.search(text):
        raise Unsupported("Sensitive or unsupported search terms.")
    if magnitude := web.earthquake_query(text):
        return Route("quakes", magnitude)
    if match := recent.REPOSITORY.fullmatch(text):
        mode, repo = match.groups()
        return Route("commits" if "commit" in mode or "activity" in mode else "release", repo)
    if window := recent.research(text):
        return Route("dated", *window)
    if match := re.fullmatch(r"(?:what is (?:the )?)?capital of ([a-z][a-z '-]{1,55})", text):
        return Route("country", match[1])
    if match := re.fullmatch(r"(?:what is |describe |look up )(?:the )?(?:python|pypi) package " + PACKAGE, text):
        return Route("technical", match[1])
    version = re.fullmatch(
        r"(?:what(?: is|'s) (?:the )?)?(latest|current) (stable )?(pypi )?version of "
        r"((?:the )?(?:python|pypi) package )?" + PACKAGE + r"( on pypi)?", text)
    if version:
        adjective, stable, registry, package, name, suffix = version.groups()
        if adjective == "latest" or registry or package or suffix:
            return Route("current", name, "stable" if stable else "overview")
    if match := re.fullmatch(r"(?:(?:find|list|show) )?(?:academic |research )?(?:papers|studies) "
                             r"(?:on|about) ([a-z][a-z0-9 -]{2,75})", text):
        if not re.search(r"\b(?:latest|recent|since|before|after|today|not|except|without|20\d\d)\b", match[1]):
            return Route("academic", match[1])
    if match := re.fullmatch(r"(?:what is the )?income group of ([a-z][a-z '-]{1,55})", text):
        return Route("income", match[1])
    if match := re.fullmatch(r"what region is ([a-z][a-z '-]{1,55}) in", text):
        return Route("region", match[1])
    if match := rates.QUERY.fullmatch(text):
        return Route("rates", " ".join(match.groups()).upper())
    topic = reference.subject(query)
    # Do not interpret a long, multi-clause question as a literal page title.
    if topic and (topic[1] != "overview" or len(topic[0].split()) < 6
                  or not web.eligible(text, web_enabled)):
        return Route("reference", *topic)
    if web.eligible(text, web_enabled):
        return Route("web" if web_enabled else "fulltext", text)
    raise Unsupported("Try a public subject, dated papers, PyPI version or GitHub owner/repository release.")


class Paused(Exception):
    def __init__(self, seconds):
        self.seconds = seconds


class Missing(Exception):
    pass


def clean(value, size=300):
    if not isinstance(value, str) or not value.strip() or len(value) > size:
        raise ValueError
    return " ".join(value.split())


def normalize(name):
    return re.sub(r"[-_.]+", "-", name.casefold())


def summarize(plan, data):
    topic = plan.topic
    if plan.category == "reference":
        return reference.introduction(topic, data, Missing, Unsupported, plan.intent)
    if plan.category in ("country", "region", "income"):
        meta, rows = data
        if meta["pages"] != 1 or not isinstance(rows, list):
            raise ValueError
        def field(row):
            if plan.category == "country":
                return row["capitalCity"]
            return row["region" if plan.category == "region" else "incomeLevel"]["value"]
        found = {(r["iso2Code"], field(r)) for r in rows
                 if r["region"]["id"] != "NA" and field(r)
                 and (topic in (r["iso2Code"].lower(), r["id"].lower())
                      or topic.replace(" ", "") == r["name"].casefold().replace(" ", ""))}
        if not found:
            raise Missing
        if len(found) != 1:
            raise Unsupported("Conflicting country records.")
        code, capital = found.pop()
        if not re.fullmatch("[A-Z]{2}", code):
            raise ValueError
        label = {"country": "capital", "income": "income group", "region": "region"}[plan.category]
        sentence = f"The World Bank lists {clean(capital)} as the {label} of {topic.title()}."
        return sentence, [f"{BANK}/{code}?format=json"], f"The {label} of {topic.title()} is {capital}."
    if plan.category in ("technical", "current"):
        info = data["info"]
        if normalize(info["name"]) != normalize(topic) or info["yanked"] is not False:
            raise Missing
        version = clean(info["version"], 64)
        if plan.category == "current" and not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*(?:\.post[0-9]+)?", version):
            if plan.intent == "stable":
                raise Missing
            return ("PyPI returned project metadata but a stable version could not be verified.",
                    [f"https://pypi.org/project/{topic}/"], "A matching public record was found.")
        sentence = f"PyPI lists {topic} version {version}."
        answer = sentence
        if plan.category == "technical":
            answer += " Publisher description: " + clean(info["summary"], 600)
        brief = sentence if len(sentence) <= 80 else f"The PyPI version is {version}."
        return answer, [f"https://pypi.org/project/{topic}/"], brief
    required = set(re.findall("[a-z0-9]+", topic)) - {"a", "an", "of", "the", "and", "in", "for", "on"}
    if not required:
        raise Unsupported("A substantive research topic is required.")
    records, dates = {}, {}
    for work in data["message"]["items"]:
        if work.get("type") not in {"journal-article", "proceedings-article", "posted-content"}:
            continue
        titles = work.get("title")
        if not titles or not isinstance(titles, list) or not isinstance(titles[0], str):
            continue
        title = " ".join(titles[0].split())
        doi = work["DOI"].lower()
        if (not required <= set(re.findall("[a-z0-9]+", title.lower()))
                or len(title) > 300 or not re.fullmatch(r"10\.\d{4,9}/[-a-z0-9._;()/]+", doi)):
            continue
        if doi in records and records[doi].casefold() != title.casefold():
            raise Unsupported("Conflicting titles for the same DOI.")
        if plan.category == "dated":
            day = recent.publication(work, plan.intent)
            if not day:
                continue
            if doi in dates and dates[doi] != day:
                raise Unsupported("Conflicting publication dates.")
            dates[doi] = day
        records[doi] = title
    if not records:
        raise Missing
    chosen = list(records.items())[:3]
    if dates:
        chosen = [(doi, f"{dates[doi]} {records[doi]}")
                  for doi in sorted(dates, key=dates.get, reverse=True)[:3]]
    answer = "Crossref title matches (metadata only, findings not evaluated):\n"
    answer += "\n".join(f"[{i}] {title}" for i, (_, title) in enumerate(chosen, 1))
    return answer, ["https://doi.org/" + quote(doi, safe="/") for doi, _ in chosen], (
        f"{len(chosen)} paper {'title matches' if len(chosen) == 1 else 'titles match'} the search.")


class PublicSearch:
    def __init__(self, transport=None, web_key=None):
        self.web_key = web_key
        self.transport = transport
        self.cache = OrderedDict()
        self.next_read = {}

    async def search(self, plan, quota=None):
        topic = plan.topic
        if plan.category in ("fulltext", "web", "quakes"):
            url, params = web.request(plan)
        elif plan.category in recent.REPOS:
            url, params = recent.endpoint(plan)
        elif plan.category == "dated":
            today = datetime.now(timezone.utc).date()
            url, params = WORKS, {"query.title": topic, "rows": 12,
                                  "select": "title,DOI,type,published",
                                  "filter": f"from-pub-date:{plan.intent},until-pub-date:{today}",
                                  "sort": "relevance", "order": "desc"}
        elif plan.category == "academic":
            url, params = WORKS, {"query.title": topic, "rows": 8, "select": "title,DOI,type"}
        elif plan.category == "rates":
            url, params = rates.URL, {}
        elif plan.category == "reference":
            url, params = reference.API, reference.parameters(topic)
        elif plan.category in ("country", "region", "income"):
            url, params = BANK, {"format": "json", "per_page": 400}
        else:
            url, params = PYPI + normalize(topic) + "/json", {}
        key = plan
        if key in self.cache:
            expires, answer = self.cache[key]
            if time.monotonic() < expires:
                self.cache.move_to_end(key)
                if plan.category == "rates":
                    if not rates.fresh(answer[0]):
                        raise Missing
                    return answer[1]
                return answer
        host = httpx.URL(url).host
        wait = self.next_read.get(host, 0) - time.monotonic()
        if wait > 1.2:
            raise Paused(math.ceil(wait))
        if wait > 0:
            await asyncio.sleep(wait)
        self.next_read[host] = time.monotonic() + 1.1
        async with httpx.AsyncClient(transport=self.transport, timeout=20 if url == WORKS else 8,
                                     trust_env=False, follow_redirects=False,
                                     headers={"User-Agent": "BountySenseAI/1.0 (https://github.com/Golu543/BountySense-AI)",
                                              "Accept-Encoding": "identity"}) as client:
            if quota is not None:
                quota.reserve("core")
            method, options = "GET", {"params": params}
            if plan.category == "web":
                if not self.web_key or url != web.BRAVE:
                    raise Missing
                method = "POST"
                options = {"json": params, "headers": {"X-Subscription-Token": self.web_key}}
            miner_trace.mark(upstream_attempted=True)
            async with client.stream(method, url, **options) as response:
                if quota is not None:
                    quota.observe("core", response)
                if response.status_code in (403, 429) or "retry-after" in response.headers:
                    delay = response.headers.get("retry-after", "60")
                    seconds = 60
                    if re.fullmatch(r"[0-9]{1,10}", delay):
                        seconds = max(1, int(delay))
                    else:
                        try:
                            seconds = max(1, math.ceil(parsedate_to_datetime(delay).timestamp() - time.time()))
                        except (ValueError, TypeError, OverflowError):
                            pass
                    self.next_read[host] = time.monotonic() + seconds
                    raise Paused(seconds)
                if response.status_code == 404:
                    raise Missing
                response.raise_for_status()
                if response.headers.get("content-encoding", "identity") != "identity":
                    raise ValueError
                raw = bytearray()
                async for chunk in response.aiter_bytes(65536):
                    raw.extend(chunk)
                    if len(raw) > (65536 if plan.category == "rates" else 4_000_000):
                        raise ValueError
        data = raw if plan.category == "rates" else json.loads(raw)
        if plan.category in ("reference", "fulltext") and isinstance(data, dict) and "error" in data:
            if data["error"].get("code") in ("ratelimited", "maxlag"):
                self.next_read[host] = time.monotonic() + 60
                raise Paused(60)
            raise ValueError
        if plan.category == "rates":
            text, urls, brief, published = rates.quote(topic, raw, Missing)
        elif plan.category in ("web", "fulltext", "quakes"):
            text, urls, brief = web.evidence(plan, data, Missing)
        elif plan.category in recent.REPOS:
            text, urls, brief = recent.repository(plan, data, Missing)
        else:
            text, urls, brief = summarize(plan, data)
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        answer = SearchAnswer(answer=f"{text}\nRetrieved {stamp}.", sources=urls, brief=plain_brief(brief))
        if plan.category in ("web", "quakes"):
            return answer
        cached = (published, answer) if plan.category == "rates" else answer
        ttl = 60 if plan.category in (*recent.REPOS, "current", "dated") else 120
        self.cache[key] = time.monotonic() + ttl, cached
        self.cache.move_to_end(key)
        if len(self.cache) > 48:
            self.cache.popitem(last=False)
        return answer
