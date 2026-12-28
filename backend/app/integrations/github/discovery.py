"""Read-only discovery. Results are leads, never proof of payment."""
import argparse
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

API = "https://api.github.com/search/issues"
MIRRORS = {"bounty-plaza", "bounty-board", "bounty-bot", "floky-board", "bountyscout"}
AMOUNT = re.compile(r"(?<![\w.])(?:US\$|\$|USD\s+)\s*(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?(?![\w.,]|\s*%)", re.I)
PROPOSAL = re.compile(r"\b(propos(?:al|ed|e)|asking|suggestion|would you|requesting a bounty|bounty claim)\b", re.I)
RESTRICTED = re.compile(r"core[- ]team only|external contributors are not eligible|internal only", re.I)
UNPAID = re.compile(r"compensation\s*:\s*(none|unpaid)|no standalone github payout|no monetary reward|\bunpaid\b", re.I)


def classify(item, minimum=50, maximum=500):
    title = item["title"]
    url = item["html_url"]
    repo = "/".join(url.split("/")[3:5])
    labels = {label["name"].lower() for label in item.get("labels", [])}
    words = title + "\n" + (item.get("body") or "")
    amounts = {Decimal(m[1].replace(",", "") + "." + (m[2] or "0"))
               for m in AMOUNT.finditer(title)}
    if item.get("state") != "open" or "pull_request" in item:
        reason = "not_open_issue"
    elif repo.split("/")[-1].lower() in MIRRORS or re.search(r"[\w.-]+/[\w.-]+#\d+", title):
        reason = "possible_repost"
    elif "zero-bounty" in labels or 0 in amounts or UNPAID.search(words):
        reason = "unpaid_signal"
    elif RESTRICTED.search(words):
        reason = "restricted"
    elif PROPOSAL.search(title) or "bounty proposal" in words.lower():
        reason = "proposal_or_claim"
    elif item.get("assignees"):
        reason = "assigned_review"
    elif len(amounts) != 1 or re.search(r"\d\s*[-–—]\s*\$?\d|up to|prize pool|\b(?:CAD|AUD|SGD|USDC|USDT)\b", title, re.I):
        reason = "unclear_amount"
    elif not minimum <= next(iter(amounts)) <= maximum:
        reason = "outside_range"
    else:
        reason = "manual_review"
    return dict(repo=repo, title=title, url=url, reason=reason,
                title_amounts=[str(x) for x in sorted(amounts)],
                payment="unverified", eligibility="unknown", competing_prs=None,
                comment_count=item.get("comments"), created_at=item.get("created_at"))


def discover(language="Python", pages=1, minimum=50, maximum=500, fetch=None, title_search=False):
    if not re.fullmatch(r"[A-Za-z0-9+#.-]{1,30}", language):
        raise ValueError("Use one language, e.g. Python or TypeScript")
    if not 1 <= pages <= 5 or minimum < 1 or maximum < minimum:
        raise ValueError("Use 1-5 pages and a positive ordered reward range")
    term = "bounty in:title" if title_search else "label:bounty"
    query = f"is:issue is:open {term} language:{language}"
    rows, warnings = {}, []
    with requests.Session() as session:
        retry = Retry(total=2, backoff_factor=0.5, status_forcelist=[502,503,504],
                      respect_retry_after_header=False, raise_on_status=False)
        session.mount("https://", HTTPAdapter(max_retries=retry))
        session.headers.update({"Accept":"application/vnd.github+json","User-Agent":"BountySense-Discovery"})
        if os.getenv("GITHUB_TOKEN"):
            session.headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
        get = fetch or session.get
        for page in range(1, pages+1):
            response = get(API, params=dict(q=query, sort="created", order="desc",
                           per_page=50, page=page), timeout=(6,25), allow_redirects=False)
            if response.status_code in (403,429):
                raise RuntimeError("GitHub denied access or rate limited. Check token or retry later.")
            if response.status_code != 200:
                raise RuntimeError(f"GitHub HTTP {response.status_code}")
            data = response.json()
            if data.get("incomplete_results"):
                warnings.append(f"Page {page} is incomplete")
            for item in data["items"]:
                rows[item["id"]] = classify(item, minimum, maximum)
            if len(data["items"]) < 50:
                break
    results = list(rows.values())
    return dict(query=query, fetched_at=datetime.now(timezone.utc).isoformat(),
                amount_range=[minimum, maximum], warnings=warnings, scanned=len(results),
                counts=dict(Counter(row["reason"] for row in results)),
                candidates=[r for r in results if r["reason"]=="manual_review"],
                other_results=[r for r in results if r["reason"]!="manual_review"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--language", default="Python")
    parser.add_argument("--pages", type=int, default=1)
    parser.add_argument("--minimum", type=int, default=50)
    parser.add_argument("--maximum", type=int, default=500)
    parser.add_argument("--title-search", action="store_true")
    args = parser.parse_args()
    try:
        result = discover(**vars(args))
    except (requests.RequestException, RuntimeError, ValueError, KeyError) as error:
        sys.exit(f"Search failed: {error}")
    print(json.dumps(result, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
