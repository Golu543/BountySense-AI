"""Opt-in v5 API. Keep v4 endpoints and share one timeline budget per scan."""
import os
from datetime import datetime, timezone
from decimal import Decimal
from itertools import zip_longest
from typing import Annotated

import requests
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import main as base
from ..integrations.github import verify
from ..integrations.github.quota import BudgetSession
from ..services.rank import DEFAULT, rank

app = FastAPI(title="BountySense AI", version="0.5.0")
app.get("/health")(lambda: {"status": "ok", "version": app.version})
app.get("/v1/demo")(base.demo)
app.post("/v1/search")(base.search)
Language = Annotated[str, Field(pattern=r"^[A-Za-z0-9+#.-]{1,30}$")]


class AdvancedSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    languages: list[Language] = Field(default_factory=lambda: ["Python", "TypeScript"],
                                      min_length=1, max_length=3)
    minimum: int = Field(default=20, ge=1, le=100000)
    maximum: int = Field(default=1000, ge=1, le=100000)
    pages: int = Field(default=1, ge=1, le=2)
    limit: int = Field(default=10, ge=1, le=15)
    depth: int = Field(default=1, ge=1, le=2)
    skills: list[base.Skill] = Field(default_factory=lambda: DEFAULT.split(","),
                                     min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_settings(self):
        if self.minimum > self.maximum:
            raise ValueError("Invalid reward range")
        if len(set(lang.casefold() for lang in self.languages)) != len(self.languages):
            raise ValueError("Languages must be distinct")
        if len(self.languages) * self.pages * 2 > 8:
            raise ValueError("Reduce pages or languages to stay within 8 search requests")
        return self


def explain(row):
    if row["status"] != "unclear_or_conflicting":
        return row["status"]
    amounts = {Decimal(a) for e in row["evidence"] if e["kind"] == "repo_role_amount"
               for a in e["amounts"]}
    if not amounts:
        if any(e["kind"] == "mention_only" for e in row["evidence"]):
            return "mention_without_qualifying_repo_offer"
        return "no_qualifying_amount_detected"
    if len(amounts) > 1:
        return "multiple_repo_amounts"
    return "title_amount_mismatch"


def scan(session, settings):
    streams, counts, warnings = [], {}, []
    for language in settings.languages:
        for strategy in ("label", "title"):
            key = f"{language}/{strategy}"
            rows, notices = verify.search(session, language, settings.pages, strategy == "title")
            streams.append(rows)
            counts[key] = len(rows)
            warnings.extend(f"{key} {notice}" for notice in notices)
    # Interleave streams so the first query doesn't win every equal-score tie.
    unique = {}
    for group in zip_longest(*streams):
        for item in group:
            if item is not None:
                unique[item["id"]] = item
    snap = verify.review(session, list(unique.values()), settings.limit, settings.depth,
                         settings.minimum, settings.maximum)
    snap["settings"] = settings.model_dump()
    snap["checked_at"] = datetime.now(timezone.utc).isoformat()
    snap["warnings"] = warnings + ["Timeline scan stopped early."] * len(snap["warnings"])
    report = rank(snap, settings.skills)
    by_url = {r["url"]: r for r in snap["results"]}
    for held in report["held"]:
        row = by_url[held["url"]]
        held["detail"] = explain(row) if held["reason"] == row["status"] else held["reason"]
        held["title"] = row["title"]
    pending = snap["eligible_for_checks"] - snap["checked"]
    return dict(report, mode="live", settings=snap["settings"], query_counts=counts,
                duplicate_hits=sum(counts.values()) - len(unique),
                complete_checks=snap["complete_checks"], unchecked=pending,
                partial=bool(snap["warnings"] or pending or snap["complete_checks"] < snap["checked"]))


@app.post("/v2/search")
def advanced(settings: AdvancedSearch):
    """Combine title and label searches. Payment and eligibility remain unverified."""
    if not base.slot.acquire(blocking=False):
        raise HTTPException(429, "A scan is already running.")
    try:
        with BudgetSession() as session:
            session.headers.update({"User-Agent": "BountySense-Local", "Accept": "application/vnd.github+json"})
            if os.getenv("GITHUB_TOKEN"):
                session.headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
            return scan(session, settings)
    except verify.ApiError as exc:
        if str(exc) in ("GitHub HTTP 403", "GitHub HTTP 429"):
            raise HTTPException(503, "GitHub access denied or rate limited. Retry later.") from None
        raise HTTPException(502, "GitHub search failed.") from None
    except requests.Timeout:
        raise HTTPException(504, "GitHub timeout.") from None
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError, ArithmeticError):
        raise HTTPException(502, "GitHub data unavailable or malformed.") from None
    finally:
        base.slot.release()
