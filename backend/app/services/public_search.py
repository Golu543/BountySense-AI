"""Route public questions to fixed provider endpoints and validate their evidence."""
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

from .miner_query import Unsupported, discovery, parse
from .search_policy import public_terms
from .. import miner_trace
from . import organization, rates, recent, records, reference, tavily, web, web_evidence, web_updates
from .telegraph import SearchAnswer, plain_brief

BANK = records.BANK
PYPI = "https://pypi.org/pypi/"
WORKS = "https://api.crossref.org/works"
PACKAGE = r"([a-z0-9](?:[a-z0-9._-]{0,60}[a-z0-9])?)"


@dataclass(frozen=True)
class Route:
    category: str
    topic: str
    intent: str = "overview"


def normalized(query):
    query = " ".join(query.replace("’", "'").split()).rstrip("?.! ")
    query = re.sub(r"^(?:what|who|where|when)'s\b", lambda m: m[0][:-2] + " is", query, flags=re.I)
    query = re.sub(r"^(?:please[ ,]+|(?:can|could|would) you (?:please )?|"
                   r"(?:help me |i want to |i'd like to )|tell me (?=(?:who|what|where|when|how) ))+", "", query, flags=re.I)
    query = re.sub(r"^(?:search(?: the web)? for|look up|find|show|list) (?:me )?(?:the )?(?="
                   r"(?:latest|current|recent|newest|most recent|who|what|where|when|how)\b)", "", query, flags=re.I)
    query = re.sub(r"\b(?:most recent|newest)\b", "latest", query, flags=re.I)
    query = re.sub(r"\bcapital city of\b", "capital of", query, flags=re.I)
    query = re.sub(r"^(?:which|what) (?:github )?(release|version) is (?:the )?latest (?:for|of) ",
                   r"latest \1 of ", query, flags=re.I)
    query = re.sub(r"^(?:what is (?:the )?)?latest (?:github )?releases? (?:for|of) ",
                   "latest release of ", query, flags=re.I)
    query = re.sub(r"^(?:latest|recent) (github )?commit\b", r"recent \1commits", query, flags=re.I)
    query = re.sub(r"^(?:(?:find|show|list|search for) )?((?:(?:latest|recent|research|academic) )*)"
                   r"(?:paper|study|publications?|articles?) (on|about) ", r"\1papers \2 ", query, flags=re.I)
    query = re.sub(r"^(?:show|give|tell) me (?!about )(?:the )?", "", query, flags=re.I)
    query = re.sub(r"^where (?:is|are) (?:the )?(?:corporate )?(?:headquarters|head office) of (.+?)(?: located)?$",
                   r"where is \1 headquartered", query, flags=re.I)
    query = re.sub(r"^(?:the )?capital of ", "capital of ", query, flags=re.I)
    query = re.sub(r"^what is the ((?:current )?(?:ceo|chief executive|president) of .+) called$",
                   r"who is the \1", query, flags=re.I)
    query = re.sub(r"^what is the world bank income group of ", "what is the income group of ", query, flags=re.I)
    query = re.sub(r"^list the ", "list ", query, flags=re.I)
    query = re.sub(r"^which region is ", "what region is ", query, flags=re.I)
    query = re.sub(r"^which version of ([a-z0-9._-]+) is (?:the )?latest on pypi$",
                   r"latest pypi version of \1", query, flags=re.I)
    return public_terms(query)


def route(query, *, web_enabled=False):
    query = normalized(query)
    text = query.lower()
    if web.sensitive(text):
        miner_trace.mark(route_rejection="sensitive")
        raise Unsupported("Sensitive or unsupported search terms.")
    if discovery(text):
        try:
            parse(query)
        except Unsupported:
            miner_trace.mark(route_rejection="discovery_filters")
            raise
        return Route("bounty" if re.search(r"\bbount", text) else "developer", query)
    if magnitude := records.earthquake(text):
        return Route("quakes", magnitude)
    if name := organization.executive(text):
        return Route("organization", name, "ceo")
    if stat := records.statistic(text):
        return Route("indicator", *stat)
    if match := recent.REPOSITORY.fullmatch(text):
        mode, repo = match.groups()
        return Route("commits" if "commit" in mode or "activity" in mode else "release", repo)
    release = web_updates.release_query(text)
    if (release and release[1] == "stable" and release[0] in recent.LANGUAGE_REPOS
            and not re.search(r"\b(?:pypi|framework)\b", text)):
        return Route("release", recent.LANGUAGE_REPOS[release[0]], "stable")
    if window := recent.research(text):
        return Route("dated", *window)
    if match := re.fullmatch(r"(?:what is (?:the )?)?capital of ([^\W\d_][\w '’-]{1,55})", text):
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
        if not web.PERIOD.search(text) and not re.search(
                r"\b(?:latest|recent|since|before|after|today|not|except|without|20\d\d)\b", match[1]):
            return Route("academic", match[1])
    if match := re.fullmatch(r"(?:what is the )?income group of ([a-z][a-z '-]{1,55})", text):
        return Route("income", match[1])
    if match := re.fullmatch(r"what region is ([a-z][a-z '-]{1,55}) in", text):
        return Route("region", match[1])
    if match := rates.QUERY.fullmatch(text):
        return Route("rates", " ".join(match.groups()).upper())
    topic = None if web.general(text) else reference.subject(query)
    # Do not interpret a long, multi-clause question as a literal page title.
    if topic and (topic[1] != "overview" or len(topic[0].split()) < 6
                  or not web.eligible(text, web_enabled)):
        return Route("reference", *topic)
    if web.eligible(text, web_enabled):
        if not web_enabled and web.NOW.search(text) and web.headlines(text):
            return Route("news", text)
        return Route("web" if web_enabled else "fulltext", text)
    miner_trace.mark(route_rejection="no_eligible_provider")
    raise Unsupported("Try a public subject, dated papers, PyPI version or GitHub owner/repository release.")


class Paused(Exception):
    def __init__(self, seconds):
        self.seconds = seconds


class Missing(Exception):
    pass


class EmptyIndex(Missing):
    """A successful Tavily request returned no results."""


class NoPassage(Missing):
    """The provider returned a search document, but no passage could be cited."""


def clean(value, size=300):
    if not isinstance(value, str) or not value.strip() or len(value) > size:
        raise ValueError
    return " ".join(value.split())


def normalize(name):
    return re.sub(r"[-_.]+", "-", name.casefold())


def summarize(plan, data, *, fallback=False):
    topic = plan.topic
    if plan.category == "reference":
        return reference.introduction(topic, data, Missing, Unsupported, plan.intent, fallback=fallback)
    if plan.category in ("country", "region", "income"):
        row = records.country(topic, data, Missing, Unsupported)
        code = row["iso2Code"]
        capital = (row["capitalCity"] if plan.category == "country" else
                   row["region" if plan.category == "region" else "incomeLevel"]["value"])
        if not capital:
            raise Missing
        capital = clean(capital)
        if not re.fullmatch("[A-Z]{2}", code):
            raise ValueError
        label = {"country": "capital", "income": "income group", "region": "region"}[plan.category]
        sentence = f"The World Bank lists {capital} as the {label} of {topic.title()}."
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
            summary = clean(info["summary"], 600)
            answer += " Publisher description: " + summary
            sentence = f"{topic} is described as {summary.rstrip('.')}."
        brief = sentence if len(sentence) <= 80 or plan.category == "technical" else f"The PyPI version is {version}."
        return answer, [f"https://pypi.org/project/{topic}/"], brief
    required = set(re.findall("[a-z0-9]+", topic)) - {"a", "an", "of", "the", "and", "in", "for", "on"}
    if not required:
        raise Unsupported("A substantive research topic is required.")
    titles_by_doi, dates = {}, {}
    for work in data["message"]["items"]:
        if work.get("type") not in {"journal-article", "proceedings-article", "posted-content"}:
            continue
        # Crossref also categorizes journal news and editorials as articles.
        if (re.search(r"(?:^|[./_-])(?:newsarticle|editorial|correction|retraction)(?:$|[./_-])",
                      work.get("DOI", ""), re.I) or work.get("subtype") in {"news", "editorial"}):
            continue
        titles = work.get("title")
        if not titles or not isinstance(titles, list) or not isinstance(titles[0], str):
            continue
        title = " ".join(titles[0].split())
        if (web_evidence.INJECTION.search(title)
                or re.search(r"[<>|\x00-\x1f]|https?://|\[.*?\]\(", title, re.I)):
            continue
        doi = work["DOI"].lower()
        if (not required <= set(re.findall("[a-z0-9]+", title.lower()))
                or len(title) > 300 or not re.fullmatch(r"10\.\d{4,9}/[-a-z0-9._;()/]+", doi)):
            continue
        if doi in titles_by_doi and titles_by_doi[doi].casefold() != title.casefold():
            raise Unsupported("Conflicting titles for the same DOI.")
        if plan.category == "dated":
            day = recent.publication(work, plan.intent)
            if not day:
                continue
            if doi in dates and dates[doi] != day:
                raise Unsupported("Conflicting publication dates.")
            dates[doi] = day
        titles_by_doi[doi] = title
    if not titles_by_doi:
        raise Missing
    chosen = list(titles_by_doi.items())[:3]
    if dates:
        chosen = [(doi, f"{dates[doi]} {titles_by_doi[doi]}")
                  for doi in sorted(dates, key=dates.get, reverse=True)[:3]]
    answer = "Crossref title matches (metadata only, findings not evaluated):\n"
    answer += "\n".join(f"[{i}] {title} (DOI {doi})" for i, (doi, title) in enumerate(chosen, 1))
    brief = f"Crossref lists {len(chosen)} matching titles on {topic}."
    if dates:
        brief = f"One matching paper on {topic} was published on {dates[chosen[0][0]]}."
    for doi, _ in chosen:
        title = titles_by_doi[doi].rstrip(".")
        candidate = (f"{title} was published on {dates[doi]}." if dates else f"Crossref lists {title}.")
        if plain_brief(candidate) == candidate:
            brief = candidate
            break
    return answer, ["https://doi.org/" + quote(doi, safe="/") for doi, _ in chosen], brief


class PublicSearch:
    def __init__(self, transport=None, web_key=None, tavily_client=None):
        self.web_key = (web_key or "").strip() or None
        self.tavily = tavily_client
        self.transport = transport
        self.cache = OrderedDict()
        self.next_read = {}
        self.countries_until = 0
        self.countries = None

    @property
    def indexed(self):
        return bool(self.tavily or self.web_key)

    def alternatives(self, plan, text):
        """Ordered, finite plan. No recursive retries or cross-provider credentials."""
        if plan.category != "web":
            yield plan
        if plan.category == "reference" and plan.intent in ("headquarters", "founded"):
            yield Route("organization", plan.topic, plan.intent)
        if text and self.indexed and web.eligible(text, True):
            if self.tavily:
                yield Route("tavily", text)
            if self.web_key and len(text.split()) <= 75:
                yield Route("web", text)
        if plan.category == "reference":
            if plan.intent in ("overview", "person") and len(plan.topic.split()) > 1:
                yield Route("title", plan.topic, plan.intent)
        elif plan.category in ("web", "fulltext") and web.eligible(text, False):
            if plan.category == "web":
                if web.NOW.search(text) and web.headlines(text):
                    yield Route("news", text)
                    return
                yield Route("fulltext", text)
            # At most one distinct keyless refinement. Never repeat an index call.
            if web.acronym(text):
                yield Route("expansion", text)
            elif (not web.NOW.search(text) and 2 <= len(web.topic_terms(text)) <= 6
                  and " known as " not in text):
                yield Route("phrase", text)

    async def resolve(self, plan, query=None, quota=None):
        text = normalized(query).lower() if query else plan.topic
        failure = None
        empty_index = False
        refine = False
        for candidate in self.alternatives(plan, text):
            category = candidate.category
            if category in ("expansion", "phrase") and not refine:
                continue
            if (plan.category == "web" and category == "fulltext" and not empty_index
                    and web.NOW.search(text) and not web.PERIOD.search(text)):
                continue
            if candidate != plan:
                miner_trace.mark(fallback=category)
            try:
                if category in recent.REPOS:
                    result = await self.search(candidate, quota)
                else:
                    result = await self.search(candidate)
                if result.direct:
                    miner_trace.mark(provider=category)
                    return result
            except web.Conflict:
                miner_trace.mark(conflict=True)
                if category == "tavily":
                    miner_trace.mark(tavily_status="conflict")
                raise Missing from None
            except Missing as exc:
                if category == "web" and not self.tavily:
                    raise
                if category == "tavily":
                    empty_index = isinstance(exc, EmptyIndex)
                    miner_trace.mark(tavily_status="no_evidence")
                if category == "fulltext" and isinstance(exc, NoPassage):
                    # Rephrase a successful search, never retry an unavailable endpoint.
                    refine = plan.category == "fulltext" or empty_index
            except tavily.Unavailable as exc:
                miner_trace.mark(tavily_status=exc.reason)
                failure = exc
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                if not self.indexed:
                    raise
                failure = exc
            except (httpx.HTTPStatusError, Paused) as exc:
                if not self.indexed or category == "web":
                    raise
                failure = exc
        if failure:
            raise failure
        raise Missing

    async def search(self, plan, quota=None):
        topic = plan.topic
        if plan.category == "tavily":
            url, params = tavily.URL, {}
        elif plan.category in ("fulltext", "web", "quakes", "news", "expansion", "phrase"):
            url, params = web.request(plan)
        elif plan.category == "organization":
            url, params = reference.API, organization.parameters(topic, plan.intent)
        elif plan.category == "title":
            url, params = reference.API, reference.parameters("")
            del params["titles"]
            params.update(generator="search", gsrsearch=topic, gsrnamespace=0, gsrlimit=4, exlimit=4)
        elif plan.category in recent.REPOS:
            url, params = recent.endpoint(plan)
        elif plan.category == "dated":
            today = datetime.now(timezone.utc).date()
            start, _, end = plan.intent.partition("/")
            url, params = WORKS, {"query.title": topic, "rows": 12,
                                  "select": "title,DOI,type,published",
                                  "filter": f"from-pub-date:{start},until-pub-date:{end or today}",
                                  "sort": "relevance", "order": "desc"}
        elif plan.category == "academic":
            url, params = WORKS, {"query.title": topic, "rows": 8, "select": "title,DOI,type"}
        elif plan.category == "rates":
            url, params = rates.URL, {}
        elif plan.category == "reference":
            url, params = reference.API, reference.parameters(topic)
        elif plan.category in ("country", "region", "income", "indicator"):
            url, params = BANK, {"format": "json", "per_page": 400}
        elif plan.category in ("current", "technical"):
            url, params = PYPI + normalize(topic) + "/json", {}
        else:
            raise Missing
        key = plan
        if key in self.cache:
            expires, answer = self.cache[key]
            if time.monotonic() < expires:
                self.cache.move_to_end(key)
                miner_trace.mark(cache_hit=True)
                if plan.category == "rates":
                    if not rates.fresh(answer[0]):
                        raise Missing
                    return answer[1]
                return answer
        if plan.category == "indicator":
            if self.countries_until <= time.monotonic():
                countries = await self.fetch(plan, url, params)
                records.country(topic, countries, Missing, Unsupported)
                self.countries = countries
                self.countries_until = time.monotonic() + 600
            code = records.country(topic, self.countries, Missing, Unsupported)["id"]
            if not re.fullmatch("[A-Z]{3}", code):
                raise Missing
            metric, year = plan.intent.split("/")
            url = f"{BANK}/{code}/indicator/{records.INDICATORS[metric]}"
            params = {"format": "json", **({"mrnev": 1} if year == "latest" else {"date": year})}
        if plan.category == "tavily":
            data = await self.tavily.search(topic)
            if not data:
                miner_trace.retrieval("tavily")["rejected"]["empty_results"] += 1
                raise EmptyIndex
            miner_trace.mark(tavily_status="ok")
        else:
            data = await self.fetch(plan, url, params, quota)
        if plan.category == "rates":
            text, urls, brief, published = rates.quote(topic, data, Missing)
        elif plan.category == "quakes":
            text, urls, brief = records.events(data, url, topic, Missing)
        elif plan.category == "indicator":
            text, urls, brief = records.indicator(plan, code, data, Missing)
        elif plan.category == "organization":
            text, urls, brief = organization.evidence(plan, data, Missing)
        elif plan.category == "title":
            pages = [p for p in data.get("query", {}).get("pages", [])
                     if p["title"].casefold() == topic.casefold()]
            if len(pages) != 1:
                raise Missing
            text, urls, brief = reference.introduction(
                topic, {"query": {"pages": pages}}, Missing, Unsupported, plan.intent)
        elif plan.category in ("web", "tavily", "fulltext", "news", "expansion", "phrase"):
            text, urls, brief = web.evidence(plan, data, NoPassage)
        elif plan.category in recent.REPOS:
            text, urls, brief = recent.repository(plan, data, Missing)
        else:
            text, urls, brief = summarize(plan, data, fallback=self.indexed)
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        answer = SearchAnswer(answer=f"{text}\nRetrieved {stamp}.", sources=urls, brief=plain_brief(brief))
        if (plan.category in ("web", "quakes", "news") or not answer.direct
                or plan.category in ("tavily", "fulltext") and web.window(topic, datetime.now(timezone.utc))[0]):
            return answer
        cached = (published, answer) if plan.category == "rates" else answer
        ttl = 60 if plan.category in (*recent.REPOS, "current", "dated", "organization") else 120
        self.cache[key] = time.monotonic() + ttl, cached
        self.cache.move_to_end(key)
        if len(self.cache) > 48:
            self.cache.popitem(last=False)
        return answer

    async def fetch(self, plan, url, params, quota=None):
        host = httpx.URL(url).host
        wait = self.next_read.get(host, 0) - time.monotonic()
        if wait > 1.2:
            raise Paused(math.ceil(wait))
        if wait > 0:
            await asyncio.sleep(wait)
        self.next_read[host] = time.monotonic() + (5.1 if url == web.NEWS else 1.1)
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
                if plan.category in ("web", "fulltext", "expansion", "phrase"):
                    miner_trace.retrieval(plan.category)["http_status"] = response.status_code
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
        if url == reference.API and isinstance(data, dict) and "error" in data:
            if data["error"].get("code") in ("ratelimited", "maxlag"):
                self.next_read[host] = time.monotonic() + 60
                raise Paused(60)
            raise ValueError
        return data
