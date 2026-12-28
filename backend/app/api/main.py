"""Local read-only API for BountySense modules 1-3."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from threading import BoundedSemaphore
from typing import Annotated, Literal

import requests
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..integrations.github import verify
from ..integrations.github.quota import BudgetSession
from ..services.rank import DEFAULT, rank

app = FastAPI(
    title="BountySense AI",
    version="0.4.0",
    description="Local bounty triage. Every lead requires independent review.",
)
DEMO = Path(__file__).resolve().parents[2] / "tests/fixtures/demo_rank.json"
slot = BoundedSemaphore(1)
Skill = Annotated[
    str,
    Field(min_length=1, max_length=40, pattern=r"^[a-zA-Z0-9+#.][a-zA-Z0-9+#. -]*$"),
]


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    language: str = Field(default="Python", pattern=r"^[A-Za-z0-9+#.-]{1,30}$")
    mode: Literal["label", "title"] = "label"
    minimum: int = Field(default=50, ge=1, le=100000)
    maximum: int = Field(default=500, ge=1, le=100000)
    pages: int = Field(default=1, ge=1, le=3)
    limit: int = Field(default=3, ge=1, le=10)
    depth: int = Field(default=1, ge=1, le=2)
    skills: list[Skill] = Field(
        default_factory=lambda: DEFAULT.split(","), min_length=1, max_length=20
    )

    @model_validator(mode="after")
    def check_bounds(self):
        if self.minimum > self.maximum:
            raise ValueError("minimum cannot exceed maximum")
        return self


@app.get("/health")
def health():
    """Process liveness only. Does not contact GitHub."""
    return {"status": "ok", "version": app.version}


@app.get("/v1/demo")
def demo():
    """Synthetic fixture only. Never contacts GitHub."""
    with DEMO.open(encoding="utf-8-sig") as f:
        return {"mode": "synthetic", **rank(json.load(f))}


def collect(settings):
    with BudgetSession() as session:
        session.headers.update(
            {"User-Agent": "BountySense-Local", "Accept": "application/vnd.github+json"}
        )
        if os.getenv("GITHUB_TOKEN"):
            session.headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
        items, warnings = verify.search(
            session, settings.language, settings.pages, settings.mode == "title"
        )
        snap = verify.review(
            session,
            items,
            settings.limit,
            settings.depth,
            settings.minimum,
            settings.maximum,
        )
    snap["settings"] = settings.model_dump()
    snap["checked_at"] = datetime.now(timezone.utc).isoformat()
    snap["warnings"] = warnings + [
        "Timeline request failed. Some checks are missing."
    ] * len(snap["warnings"])
    return snap


@app.post("/v1/search")
def search(settings: Search):
    """Read GitHub issues and rank review candidates within a bounded sample."""
    if not slot.acquire(blocking=False):
        raise HTTPException(429, "Another scan is running. Retry after it finishes.")
    try:
        snap = collect(settings)
        report = rank(snap, settings.skills)
        pending = snap["eligible_for_checks"] - snap["checked"]
        partial = bool(
            snap["warnings"] or pending or snap["complete_checks"] < snap["checked"]
        )
        count = report["ranked_count"]
        brief = f"{count} unverified leads in this sample. " + (
            "Checks incomplete." if partial else "Review evidence."
        )
        sources = list(dict.fromkeys(r["source"] for r in report["ranked"]))
        answer = [
            f"Scanned {report['scanned']} {settings.language} issues. Completed {snap['complete_checks']} timeline checks."
        ]
        if partial:
            answer.append("Coverage is partial. Check warnings and limits.")
        if not count:
            answer.append("No leads met the review criteria in the completed checks.")
        for row in report["ranked"]:
            answer.append(
                f"{row['url']} | priority {row['priority']} | amount mentioned {row['amount_mentioned']} | payment and eligibility unverified."
            )
        return {
            "mode": "live",
            "partial": partial,
            "unchecked": pending,
            "complete_checks": snap["complete_checks"],
            "settings": snap["settings"],
            "preview": {"answer": " ".join(answer), "brief": brief, "sources": sources},
            **report,
        }
    except verify.ApiError as exc:
        if str(exc) in ("GitHub HTTP 403", "GitHub HTTP 429"):
            raise HTTPException(
                503, "GitHub denied access or rate limited this search. Retry later."
            ) from None
        raise HTTPException(502, "GitHub search failed.") from None
    except requests.Timeout:
        raise HTTPException(504, "GitHub timed out.") from None
    except (
        requests.RequestException,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        ArithmeticError,
    ):
        raise HTTPException(502, "GitHub data unavailable or malformed.") from None
    finally:
        slot.release()
