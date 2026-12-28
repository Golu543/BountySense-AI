"""Rank v2 GitHub snapshots locally, with evidence gates and no network calls."""

import argparse
import json
import re
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

from ..integrations.github.verify import ISSUE, ROLE

DEFAULT = "python,pytest,fastapi,react,typescript,javascript,node.js,mongodb,sql"
WEIGHTS = {"OWNER": 45, "MEMBER": 40, "COLLABORATOR": 35}


def skill_hits(title, skills):
    return sorted(
        {
            s.strip().casefold()
            for s in skills
            if s.strip()
            and re.search(
                r"(?<![\w+#])" + re.escape(s.strip()) + r"(?![\w+#])", title, re.I
            )
        }
    )


def evaluate(row, skills, low, high):
    url = row["url"]
    if not ISSUE.fullmatch(url):
        return "invalid_url", None
    if row.get("timeline_complete") is not True:
        return "incomplete", None
    if row.get("status") != "manual_review":
        return row.get("status", "unknown"), None
    if any(e["kind"] == "restriction_or_unpaid" for e in row["evidence"]):
        return "negative_evidence", None
    evidence = [
        e
        for e in row["evidence"]
        if e["kind"] == "repo_role_amount"
        and e.get("role") in ROLE
        and e.get("author")
        and re.fullmatch(re.escape(url) + r"(?:#issuecomment-\d+)?", e.get("url") or "")
    ]
    if not evidence:
        return "missing_citation", None
    amounts = {Decimal(str(a)) for e in evidence for a in e["amounts"]}
    if len(amounts) != 1 or any(
        Decimal(str(a)) not in amounts for a in row.get("title_amounts", [])
    ):
        return "conflicting_amount", None
    amount = amounts.pop()
    if not low <= amount <= high:
        return "outside_range", None
    prs, proposals = row.get("open_prs_seen"), row.get("proposal_signals")
    if any(type(n) is not int or n < 0 for n in (prs, proposals)) or any(
        v not in ("open", "closed") for v in row.get("linked_prs", {}).values()
    ):
        return "unknown_activity", None
    hits = skill_hits(row["title"], skills)
    best = max(evidence, key=lambda e: WEIGHTS[e["role"]])
    parts = {
        "source": WEIGHTS[best["role"]],
        "skills": min(25, 15 * len(hits)),
        "activity": max(0, 30 - 10 * prs - 5 * proposals),
    }
    return "ranked", dict(
        title=row["title"],
        url=url,
        priority=sum(parts.values()),
        breakdown=parts,
        matched_skills=hits,
        amount_mentioned=str(amount),
        source=best["url"],
        source_role=best["role"],
        open_prs_seen=prs,
        proposal_signals=proposals,
        payment="unverified",
        eligibility="unknown",
    )


def rank(snapshot, skills=DEFAULT.split(",")):
    settings = snapshot.get("settings", {})
    low, high = settings.get("minimum", 50), settings.get("maximum", 500)
    ranked, held, seen = [], [], set()
    for row in snapshot["results"]:
        if row["url"] in seen:
            raise ValueError("Duplicate issue in snapshot")
        seen.add(row["url"])
        reason, candidate = evaluate(row, skills, low, high)
        if candidate:
            ranked.append(candidate)
        else:
            held.append(dict(url=row["url"], reason=reason))
    ranked.sort(key=lambda r: (-r["priority"], r["open_prs_seen"], r["url"]))
    return dict(
        checked_at=snapshot.get("checked_at"),
        scanned=snapshot.get("scanned"),
        skipped_counts=snapshot.get("skipped_counts", {}),
        reviewed=len(seen),
        ranked_count=len(ranked),
        ranked=ranked,
        held_counts=dict(Counter(h["reason"] for h in held)),
        held=held,
        warnings=snapshot.get("warnings", []),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("snapshot", type=Path)
    p.add_argument("--skills", default=DEFAULT)
    args = p.parse_args()
    try:
        data = json.loads(args.snapshot.read_text(encoding="utf-8-sig"))
        print(
            json.dumps(rank(data, args.skills.split(",")), indent=2, ensure_ascii=True)
        )
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        ArithmeticError,
    ) as exc:
        sys.exit(f"Expected a UTF-8 verification v2 JSON file. {exc}")


if __name__ == "__main__":
    main()
