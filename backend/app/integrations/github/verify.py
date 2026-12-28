"""Read-only evidence review. No payout or eligibility guarantees."""

import argparse
from collections import Counter
import json
import os
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal

import requests

from .discovery import API, PROPOSAL, RESTRICTED, UNPAID, classify

ROLE = {"OWNER", "MEMBER", "COLLABORATOR"}
ISSUE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/([1-9]\d*)")
PR = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/[1-9]\d*")
PRICE = re.compile(
    r"(?<![\w.])(?:US\$|USD\s+|\$)\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,2})?(?!\w|[.,]\d|\s*%)",
    re.I,
)
PAY = re.compile(r"\b(?:reward|bounty|payout|paid|compensation|pay|prize)\b", re.I)
STOP = re.compile(
    r"\b(?:no longer available|withdrawn|cancelled|canceled|already paid|not funded|not eligible|no bounty|no payment|no compensation)\b",
    re.I,
)
AMBIG = re.compile(
    r"\?|\b(?:up to|prize pool|USDC|USDT|ETH|CAD|AUD|SGD|proposed|budget|estimate|donated|donation)\b|\d\s*[-–—]\s*\$?\d",
    re.I,
)


def signals(record, title=False):
    role = record.get("author_association", "NONE")
    user = record.get("user") or {}
    trusted = role in ROLE and user.get("type") == "User"
    text = (record["title"] + "\n" if title else "") + (record.get("body") or "")
    for raw in text.splitlines():
        line = raw.strip().replace("**", "").replace(chr(96), "")
        if not line or line.startswith(">"):
            continue
        prices = [
            Decimal(m[1].replace(",", "") + (m[2] or "")) for m in PRICE.finditer(line)
        ]
        if RESTRICTED.search(line) or UNPAID.search(line) or STOP.search(line):
            kind = "restriction_or_unpaid"
        elif not prices or not PAY.search(line):
            continue
        elif 0 in prices:
            kind = "restriction_or_unpaid"
        elif (
            not trusted
            or PROPOSAL.search(line)
            or AMBIG.search(line)
            or len(prices) != 1
        ):
            kind = "mention_only"
        else:
            kind = "repo_role_amount"
        yield dict(
            kind=kind,
            role=role,
            author=user.get("login"),
            amounts=[str(p) for p in prices],
            url=record.get("html_url"),
            excerpt=line[:240],
            date=record.get("created_at"),
        )


def audit(item, events, complete=True, minimum=50, maximum=500):
    row = classify(item, minimum, maximum)
    evidence = list(signals(item, True))
    prs, comments, proposals = {}, set(), set()
    for event in events:
        if event.get("event") == "commented":
            comments.add(event.get("id"))
            evidence.extend(signals(event))
            if re.search(
                r"(?im)^\s*(?:#+\s*proposal\b|/claim\b|/attempt\b|/start\b)",
                event.get("body") or "",
            ):
                proposals.add(event.get("id"))
        if event.get("event") == "cross-referenced":
            src = (event.get("source") or {}).get("issue") or {}
            url = src.get("html_url") or ""
            if PR.fullmatch(url):
                prs[url] = src.get("state", "unknown")
    complete = complete and len(comments) >= (item.get("comments") or 0)
    amounts = {
        Decimal(e["amounts"][0]) for e in evidence if e["kind"] == "repo_role_amount"
    }
    reason = row["reason"]
    if reason not in ("manual_review", "unclear_amount"):
        status = reason
    elif any(e["kind"] == "restriction_or_unpaid" for e in evidence):
        status = "check_negative_signal"
    elif not complete:
        status = "incomplete"
    elif len(amounts) != 1 or any(
        Decimal(a) not in amounts for a in row["title_amounts"]
    ):
        status = "unclear_or_conflicting"
    elif not minimum <= next(iter(amounts)) <= maximum:
        status = "outside_range"
    else:
        status = "manual_review"
    row.update(
        status=status,
        evidence=evidence,
        comments_seen=len(comments),
        proposal_signals=len(proposals),
        timeline_complete=complete,
        linked_prs=prs,
        open_prs_seen=sum(v == "open" for v in prs.values()),
    )
    return row


class ApiError(Exception):
    pass


def read(session, url, **params):
    response = session.get(url, params=params, timeout=(6, 25), allow_redirects=False)
    if response.status_code != 200:
        raise ApiError(f"GitHub HTTP {response.status_code}")
    return response.json(), "next" in response.links


def search(session, language, pages, title_search):
    if not re.fullmatch(r"[A-Za-z0-9+#.-]{1,30}", language):
        raise ValueError("Use a single language")
    term = "bounty in:title" if title_search else "label:bounty"
    items, warnings = {}, []
    for n in range(1, pages + 1):
        data, more = read(
            session,
            API,
            q=f"is:issue is:open {term} language:{language}",
            sort="created",
            order="desc",
            per_page=50,
            page=n,
        )
        if data.get("incomplete_results"):
            warnings.append(f"Search page {n} incomplete")
        for item in data["items"]:
            items[item["id"]] = item
        if not more and len(data["items"]) < 50:
            break
    return list(items.values()), warnings


def review(session, items, limit=5, depth=2, minimum=50, maximum=500):
    warnings, ranked, skipped = [], [], []
    for item in items:
        prelim = audit(item, [], False, minimum, maximum)
        if prelim["status"] != "incomplete":
            skipped.append(
                dict(
                    url=prelim["url"],
                    status=prelim["status"],
                    evidence=prelim["evidence"][:2],
                )
            )
            continue
        score = max(
            (2 if s["kind"] == "repo_role_amount" else 1 for s in prelim["evidence"]),
            default=0,
        )
        ranked.append((score, item))
    ranked.sort(key=lambda pair: -pair[0])
    # Sample across repos before spending the request budget on duplicates.
    seen, first, rest = set(), [], []
    for _, item in ranked:
        url = item["html_url"]
        match = ISSUE.fullmatch(url)
        if not match:
            continue
        repo, number = match.groups()
        (rest if repo in seen else first).append((repo, number, item))
        seen.add(repo)
    results = []
    for repo, number, item in (first + rest)[:limit]:
        events, more = [], True
        try:
            for n in range(1, depth + 1):
                batch, more = read(
                    session,
                    f"https://api.github.com/repos/{repo}/issues/{number}/timeline",
                    per_page=100,
                    page=n,
                )
                events.extend(batch)
                if not more:
                    break
        except (ApiError, requests.RequestException, ValueError) as exc:
            warnings.append(f"{repo}#{number}: {exc}. Stopped to preserve API budget.")
            results.append(audit(item, events, False, minimum, maximum))
            break
        results.append(audit(item, events, more is False, minimum, maximum))
    return dict(
        scanned=len(items),
        eligible_for_checks=len(ranked),
        checked=len(results),
        complete_checks=sum(row["timeline_complete"] for row in results),
        manual_review=[r["url"] for r in results if r["status"] == "manual_review"],
        warnings=warnings,
        results=results,
        skipped_counts=dict(Counter(s["status"] for s in skipped)),
        skipped=skipped,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--language", default="Python")
    p.add_argument("--pages", type=int, choices=range(1, 6), default=2)
    p.add_argument("--limit", type=int, choices=range(1, 16), default=5)
    p.add_argument("--depth", type=int, choices=range(1, 6), default=2)
    p.add_argument("--title-search", action="store_true")
    p.add_argument("--minimum", type=int, default=50)
    p.add_argument("--maximum", type=int, default=500)
    args = p.parse_args()
    if not 0 < args.minimum <= args.maximum:
        p.error("Invalid amount range")
    with requests.Session() as session:
        session.headers.update(
            {
                "User-Agent": "BountySense-Review",
                "Accept": "application/vnd.github+json",
            }
        )
        if os.getenv("GITHUB_TOKEN"):
            session.headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
        try:
            items, warnings = search(
                session, args.language, args.pages, args.title_search
            )
            result = review(
                session, items, args.limit, args.depth, args.minimum, args.maximum
            )
        except (ApiError, requests.RequestException, ValueError, KeyError) as exc:
            sys.exit(f"Search failed: {exc}")
    result["warnings"] = warnings + result["warnings"]
    result["settings"] = vars(args)
    result["checked_at"] = datetime.now(timezone.utc).isoformat()
    print(json.dumps(result, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
