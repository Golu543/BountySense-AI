"""Telegraph v3 fields and specialist response rendering."""
import re
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from ..integrations.github.miner import GitHub, Sample
from .miner_query import parse


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    query: str = Field(min_length=1, max_length=400, pattern=r"^[^\x00-\x1f\x7f]+$")


def plain_brief(sentence):
    # Generated templates only. Keep decimal version separators, reject markup
    # and upstream punctuation that could introduce another sentence.
    if (len(sentence) <= 80 and len(sentence.encode()) <= 256
            and re.fullmatch(r"[\w +,'’&/=$€£₹%°\-]+(?:\.(?=\w)[\w +,'’&/=$€£₹%°\-]+)*\.", sentence)):
        return sentence
    return "A matching public record was found."


class SearchAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    answer: str = Field(min_length=1)
    sources: list[str]
    brief: str = Field(min_length=1, max_length=80)

    @property
    def direct(self):
        return self.brief not in {"A matching public record was found.",
                                  "The cited excerpt gives more detail than fits in one sentence."}


class SearchProvider(Protocol):
    @property
    def retry_after(self) -> int: ...

    async def search(self, query: str) -> SearchAnswer: ...


class BountyProvider:
    def __init__(self, github: GitHub):
        self.github = github

    @property
    def retry_after(self):
        return self.github.retry_after

    async def search(self, query):
        filters = parse(query)
        sample = await self.github.search(filters)
        reply = render(sample)
        if filters.window:
            reply.answer += (f"\nIssue creation window (UTC): {filters.window}. "
                             "Reward posting time may differ.")
        return reply


def render(sample: Sample) -> SearchAnswer:
    sources = []

    def cite(url):
        if url not in sources:
            sources.append(url)
        return f"[{sources.index(url) + 1}]"

    leads = [lead for lead in sample.matches if not lead.get("held_for")]
    observed = [lead for lead in sample.matches if lead.get("held_for")]
    count = len(leads)
    brief = (f"Found {count} GitHub lead{'s' if count != 1 else ''} for manual review in this sample."
             if count else "No qualifying GitHub leads were found in the reviewed sample.")
    if observed and not count:
        competing = sum(lead["held_for"] == "competing_pr" for lead in observed)
        if competing:
            brief = (f"{competing} GitHub lead{'s' if competing != 1 else ''} held for manual review "
                     "due to competing PRs.")
        else:
            brief = "No qualifying leads because competition requires manual review."
    lines = [brief, f"Oldest data {sample.timestamp}. Page {sample.page}. Coverage: "
             f"{'partial' if sample.partial else 'sample only'}, {sample.scanned} unique issues, "
             f"{sample.complete} complete timeline checks, {sample.pending} pending."]
    if not count:
        if sample.pending or sample.retryable:
            lines.append("Retry the same search after cooldown to continue pending checks.")
        elif sample.has_next:
            lines.append("Check the next page in structured discovery for more candidates.")
        elif not sample.limited and not sample.partial:
            lines.append("Try a related skill or widen the reward range and review the exclusions.")
    if sample.terminal_incomplete:
        lines.append(f"{sample.terminal_incomplete} unresolved timelines excluded from ranking.")
    if sample.retryable:
        lines.append(f"{sample.retryable} timelines can be retried on this page.")
    if sample.limited:
        lines.append("GitHub quota or access interrupted the scan. Retry after cooldown.")
    if sample.failures:
        lines.append("Partial coverage due to " + ", ".join(sorted(sample.failures)) + ".")
    for lead in (leads + observed)[:5]:
        repo_issue = lead["url"].removeprefix("https://github.com/").replace("/issues/", "#")
        if lead.get("held_for") in ("claimed", "proposal_pending"):
            lines.append(f"{repo_issue} {cite(lead['url'])} held for {lead['held_for'].replace('_', ' ')}.")
            continue
        if lead.get("held_for"):
            lines.append("Competing PR observed. Excluded from leads.")
        lines.append(f"{repo_issue} {cite(lead['url'])} advertised "
                     f"${lead['amount_mentioned']} ({lead['source_role']} "
                     f"{cite(lead['source'])}). Observed open PRs: {lead['open_prs_seen']}, "
                     f"proposal signals: {lead['proposal_signals']}.")
        if lead.get("held_for"):
            continue
        parts = lead["breakdown"]
        lines.append(f"Evidence: {lead['evidence']}. Priority {lead['priority']} "
                     f"(role {parts['source']}, skills {parts['skills']}, activity {parts['activity']}, "
                     f"freshness {parts['freshness']}). Activity date: {lead['updated']}. "
                     f"Text matches: {', '.join(lead['matched_skills']) or 'none'}.")
        if lead["high_competition"]:
            lines.append("High competition signals observed.")
    if count > 5:
        lines.append("Showing the top five by evidence, skill fit and activity.")
    if sample.board:
        lines.append("Separate board listings with existing issue activity. "
                     "Availability and eligibility need maintainer confirmation. Excluded from leads.")
        for name, amount, policy, issue in sample.board:
            lines.append(f"{name}: ${amount} on board {cite(policy)}, related issue {cite(issue)}.")
    if sample.rejected:
        lines.append("Review groups: " + ", ".join(f"{name} ({n})" for name, n in
                                                 sorted(sample.classes.items())) + ".")
        lines.append("Excluded: " + ", ".join(f"{key.replace('_', ' ')} ({value})"
                                             for key, value in sorted(sample.rejected.items())) + ".")
        for reason, url, amounts in sample.examples:
            mentions = ", ".join("$" + value for value in amounts)
            note = f" (unverified mentions: {mentions})" if mentions else ""
            lines.append(f"{cite(url)} excluded for {reason.replace('_', ' ')}{note}.")
    lines.append("Advertised amounts are repository-role statements only. No offer or payment confirmed. "
                 "Funding, eligibility and actual competition remain unverified.")
    return SearchAnswer(answer="\n".join(lines), sources=sources, brief=plain_brief(brief))
