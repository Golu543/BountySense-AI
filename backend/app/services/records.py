"""Structured public records. Reject unsupported constraints before fetching."""
from datetime import datetime, timedelta, timezone
import math
import re

BANK = "https://api.worldbank.org/v2/country"
INDICATORS = {"population": "SP.POP.TOTL", "gdp": "NY.GDP.MKTP.CD",
              "gdp per capita": "NY.GDP.PCAP.CD"}
ALIASES = {"uk": "gbr", "united states of america": "usa", "south korea": "kor",
           "egypt": "egy", "russia": "rus", "vietnam": "vnm", "turkey": "tur"}


def country(topic, data, missing, unsupported):
    meta, rows = data
    if meta["pages"] != 1 or not isinstance(rows, list):
        raise ValueError
    key = ALIASES.get(topic, topic)
    found = [r for r in rows if r["region"]["id"] != "NA"
             and key in (r["id"].lower(), r["iso2Code"].lower(), r["name"].casefold())]
    if not found:
        raise missing
    if len(found) != 1:
        raise unsupported("Conflicting country records.")
    return found[0]


def statistic(text):
    text = re.sub(r"^(?:according to (?:the )?world bank,? |world bank )|"
                  r" (?:according to|from|as reported by) (?:the )?world bank$", "", text)
    text = re.sub(r"^how many people (?:live|lived|are living) in ", "population of ", text)
    match = re.fullmatch(r"(?:(?:what (?:is|was)|find|show) )?(?:the )?"
                         r"(?:(latest|current) )?(population|gdp(?: per capita)?) (?:of|for|in) "
                         r"([^\W\d_][\w '-]{1,55}?)(?: (?:in |for )?([12]\d{3}))?", text)
    if match:
        when, metric, name, year = match.groups()
        if not (when and year):
            return name, metric + "/" + (year or "latest")


def indicator(plan, code, data, missing):
    metric, year = plan.intent.split("/")
    now = datetime.now(timezone.utc).year
    rows = data[1]
    if not rows or data[0]["pages"] != 1:
        raise missing
    found = {}
    for row in rows:
        value = row["value"]
        if (row["countryiso3code"] != code or row["indicator"]["id"] != INDICATORS[metric]
                or not re.fullmatch(r"\d{4}", row["date"])):
            raise missing
        period = int(row["date"])
        if value is None:
            continue
        if (type(value) not in (int, float) or not math.isfinite(value) or value < 0
                or period > now or period in found or metric == "population" and int(value) != value):
            raise missing
        found[period] = value
    if not found:
        raise missing
    period = max(found) if year == "latest" else int(year)
    if period not in found or year == "latest" and now - period > 3:
        raise missing
    unit = "" if metric == "population" else " current USD"
    label = metric.replace("gdp", "GDP")
    value = f"{found[period]:,.0f}{unit}"
    brief = f"{plan.topic.title()}'s {label} was {value} in {period}."
    url = f"{BANK}/{code}/indicator/{INDICATORS[metric]}?date={period}&format=json"
    return brief + " World Bank annual data [1], rounded to whole units.", [url], brief


def earthquake(text):
    if not re.search(r"\bearthquakes?\b", text):
        return None
    text = re.sub(r"\b(?:u\.s\.g\.s|us geological survey|united states geological survey)\b", "usgs", text)
    if not re.search(r"\b(?:latest|recent|last|newest|today|past|usgs)\b", text):
        return None
    # Only global, unconstrained listings and explicit past-day threshold counts.
    if re.search(r"\b(?:how many|count|number of)\b", text):
        threshold = re.search(r"\b(?:magnitude |m)?(2\.5|4\.5)(?:\+| or (?:higher|greater|larger)| and above)", text)
        day = re.search(r"\b(?:past|last) (?:24 hours|day)\b", text)
        if not threshold or not day:
            return None
        text = text.replace(threshold[0], "").replace(day[0], "")
        text = re.sub(r"\b(?:how many|number of|count|in|over|during|occurred|were)\b", "", text)
        mode = threshold[1]
    else:
        mode = "all"
    words = set(text.split())
    allowed = set("what are is where was the list show find latest newest recent last earthquake "
                  "earthquakes global worldwide recorded reported by from according to usgs of events".split())
    if words <= allowed and (mode != "all" or words.intersection({"recent", "latest", "last", "newest"})):
        return mode


def events(data, url, mode, missing):
    meta = data["metadata"]
    stamp = datetime.fromtimestamp(meta["generated"] / 1000, timezone.utc)
    if (meta.get("url") != url or meta.get("status") != 200 or type(meta["count"]) is not int
            or meta["count"] != len(data["features"])
            or not timedelta() <= datetime.now(timezone.utc) - stamp <= timedelta(minutes=15)):
        raise missing
    rows = {}
    for feature in data["features"]:
        props = feature["properties"]
        if props["type"] != "earthquake" or props.get("status") == "deleted":
            continue
        key, mag = feature["id"], props["mag"]
        instant = datetime.fromtimestamp(props["time"] / 1000, timezone.utc)
        if (not re.fullmatch(r"[a-zA-Z0-9_-]{2,40}", key) or key in rows
                or not stamp - timedelta(days=1) <= instant <= stamp):
            raise missing
        if mode != "all" and (type(mag) not in (int, float) or not -10 < mag < 11):
            raise missing
        rows[key] = instant, props
    note = f"USGS worldwide day feed generated {stamp.isoformat()} [1]."
    if mode != "all":
        # Feed membership uses rounded values. Count only measured magnitudes
        # that actually meet the requested threshold.
        count = sum(props["mag"] >= float(mode) for _, props in rows.values())
        brief = f"USGS lists {count} magnitude {mode} or larger earthquakes in the past day."
        return f"{brief} {note}", [url], brief
    if not rows:
        raise missing
    lines, urls = [], [url]
    for key in sorted(rows, key=lambda k: rows[k][0], reverse=True)[:3]:
        instant, props = rows[key]
        link = "https://earthquake.usgs.gov/earthquakes/eventpage/" + key
        mag, place = props["mag"], props["place"]
        if (props["url"] != link or type(mag) not in (int, float) or not -10 < mag < 11
                or not isinstance(place, str) or not re.fullmatch(r"[\w ,.'’()-]{2,130}", place)):
            raise missing
        urls.append(link)
        lines.append(f"M{mag} at {place}, {instant.isoformat()} [{len(urls)}].")
        if len(lines) == 1:
            brief = f"The latest USGS quake was M{mag} at {place}."
    return "\n".join([*lines, note]), urls, brief
