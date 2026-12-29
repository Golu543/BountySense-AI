"""Scope reported prices before the ordinary payment and availability gates."""
import re

from . import verify


REPORT = re.compile(
    r"\b(?:syndicated (?:from|by|announcement)|(?:auto[- ]?)?generated (?:bounty|opportunity) (?:report|analysis|digest)"
    r"|bounty (?:analysis report|scorecard|evaluation report)|aggregated from"
    r"|(?:bounty|opportunity) (?:feed|digest)[: ]|receipt:\s*(?:go|skip|no[- ]go)\b)", re.I)
AWARD = re.compile(
    r"\b(?:hackathons?|(?:grant|coding|design|open) competitions?|(?:grant |coding )?contests?"
    r"|grand prize|prize (?:money|pool|fund|distribution)|(?:first|second|third|1st|2nd|3rd)[ -]place"
    r"|leaderboard (?:rankings?|entries|rewards?|prizes?)|(?:best|top|winning) (?:team|entry|submission|solution|project|proposal)"
    r"|(?:grant|award) (?:challenge|round|applications?)|competitive (?:grant|award)s?"
    r"|judges? (?:select|choose|decide|pick|score)|ranked by (?:community|votes|judges)"
    r"|(?:highest|top)[ -]scor(?:ing|e)|competing submissions?|(?:chosen|selected|decided) by (?:a |the )?(?:jury|panel)"
    r"|(?:community|public|popular) vot(?:e|es|ing)|judging panel|winners?|finalists?|if you win|winner[- ]takes[- ]all)\b", re.I)
# A condition on who receives payment must survive price scoping. Match
# conditions and award outcomes, not isolated software terms like "ranking".
PLACEMENT = (r"(?:top|highest|best|first)[ -]ranked (?:submission|entr(?:y|ies)|"
             r"solution|project|team|proposal|applicant)s?")
OUTCOME = re.compile(
    rf"\b(?:{PLACEMENT}|(?:for|by|on|upon|requires?) winning\b"
    r"|(?:if|when) (?:your |the )?(?:submission|entry|solution|team|proposal) wins"
    r"|(?:placing|finishing|finishes|must place|must finish) (?:in (?:the )?top|first|second|third)"
    r"|(?:only )?(?:the )?top (?:\d+|one|two|three|five|ten) (?:entries|submissions|teams|solutions)"
    r"|(?:selected|chosen|picked) by (?:the |a )?(?:judges?|panel|jury)"
    r"|(?:depends? on|based on|according to|determined by|subject to|conditional on) (?:the |your )?"
    r"(?:final )?(?:leaderboard |competition )?(?:rank(?:ing)?|judging|placement|position|jury decision|judges?['\u2019]? scores?)"
    r"|(?:selected|chosen|selection) (?:from|among|over) (?:the |other |competing ){0,3}"
    r"(?:entries|proposals|submissions|solutions|applicants)"
    r"|(?:jury|judges?|panel) (?:chooses?|selects?|picks?) (?:one|a single|the best))\b", re.I)
# Only an explicit award object is local to the contest. The independent
# task and its amount must still pass scope() and the usual evidence checks.
PRIZE_AWARD = re.compile(
    r"\bonly (?:the )?winner (?:gets|receives|wins) (?:the )?(?:amount )?(?:grand )?prize"
    r"(?=\s*(?:[.;!\n]|$))", re.I)
ELIGIBILITY = re.compile(
    r"\b(?:(?:only |must be |restricted to |limited to |reserved for )(?:the |a )?"
    r"(?:winners?|finalists?|winning (?:team|entry)|top[ -]ranked (?:team|submission))"
    r"|(?:must|need to|required to) win\b|(?:winners?|finalists?) only"
    r"|(?:winners?|finalists?)\b[^.!?\n]{0,100}\b(?:can|may) (?:claim|receive) (?:this |the )?"
    r"(?:bounty|payment|reward))\b", re.I)
# Technical work on a contest system does not itself imply a prize.
OBJECT = re.compile(
    rf"\b{PLACEMENT} (?:widget|component|view|table|badge|filter)\b|"
    r"\b(?:contest|hackathon|winner|leaderboard|prize(?: pool)?) (?:website|page|ui|api|widget|screen|parser|component|dashboard|tests?)\b"
    r"|\bwinning streak (?:ui|logic|widget|counter|component)"
    r"|\b(?:implement|fix|build|test) (?:the )?winner selection\b", re.I)
PRIZE = re.compile(r"\bprize\b", re.I)
COST = re.compile(
    r"\b(?:(?:hosting|cloud|server) (?:costs?|fees?|invoice)|(?:annual|monthly) revenue|(?:project|marketing|travel) expenses?"
    r"|(?:raised|spent|saved) (?:USD |\$)|(?:historical|past|previous) (?:bounty|payout|reward)s?"
    r"|(?:estimated|potential) (?:earnings|savings)|(?:donation|sales) total)\b", re.I)
# Require explicit separation and a work description, not just another amount.
INDEPENDENT = re.compile(
    r"\b(?:separate(?:ly)?|independent(?:ly)?|unrelated|standalone)\b[^\n;.!?]{0,60}"
    r"\b(?:bounty|payment|reward|pay|payout|compensation|task)\b", re.I)
WORK = re.compile(
    r"\b(?:fix(?:ing)?|implement(?:ing)?|add(?:ing)?|build(?:ing)?|patch(?:ing)?|update|repair|"
    r"merge(?:d)?|accepted (?:pr|patch|pull request)|this (?:task|issue))\b", re.I)
BOUNDARY = re.compile(r";[ \t]*|(?<=[.!?])[ \t]+")
APPROVAL = re.compile(
    r"\b(?:(?:the |a )?(?:pr|pull request|patch|code review) approval"
    r"|approval of (?:the |a |your )?(?:pr|pull request|patch))\b", re.I)
UNRELATED = re.compile(
    r"\b(?:for (?:a different|another|some other) (?:issue|task|project)"
    r"|(?:amount|payment|reward|price) (?:refers|applies|relates) to (?:last year|a previous|another))\b", re.I)
TASK_LINK = re.compile(r"\b(?:task|ticket|work item):\s*(https://[^\s]+)", re.I)
ANALYSIS = re.compile(r'(?im)^\s*["\x27]?(?:why|analysis|score breakdown)["\x27]?\s*:')


def restricted(text):
    # Inspect the full statement independently of any separate task/award split.
    clean = OBJECT.sub("component", verify.PRICE.sub("amount", text))
    clean = PRIZE_AWARD.sub("prize", clean)
    return ELIGIBILITY.search(clean) or OUTCOME.search(clean)


def competitive(text):
    clean = OBJECT.sub("component", text)
    return bool(AWARD.search(clean) or (PRIZE.search(clean) and verify.PRICE.search(clean)))


def scope(records):
    """Mask only out-of-scope prices. Keep original text for all adverse checks."""
    copies = {}
    contest = separate = False
    for record in records:
        copy = dict(record)
        for key in ("title", "body"):
            if key not in record:
                continue
            text = record[key]
            if REPORT.search(text):
                return {}, "generated_or_syndicated"
            if UNRELATED.search(text):
                return {}, "unrelated_amount"
            if not (AWARD.search(text) or PRIZE.search(text) or COST.search(text) or INDEPENDENT.search(text)):
                continue
            parts = []
            for paragraph in re.split(r"\n\s*\n", text):
                independent = bool(INDEPENDENT.search(paragraph) and WORK.search(paragraph))
                for clause in BOUNDARY.split(paragraph):
                    amount = verify.PRICE.search(clause)
                    if competitive(clause):
                        contest = True
                        # An unpriced winner condition can qualify a preceding
                        # payment, including one in an earlier comment.
                        if not amount:
                            return {}, "competitive_award"
                        clause = verify.PRICE.sub("reported amount", clause)
                    elif COST.search(clause):
                        clause = verify.PRICE.sub("reported amount", clause)
                    elif amount and independent and verify.PAY.search(clause):
                        separate = True
                    parts.append(clause)
            copy[key] = "\n".join(parts)
        copies[id(record)] = copy
    if contest and not separate:
        return {}, "competitive_award"
    return copies, None


def announcements(items, sample):
    """Match repeats only within a repository and page, never by price alone."""
    seen = set()
    for item in items:
        title = " ".join(item["title"].casefold().split())
        body = item["body"] or ""
        report = REPORT.search(title + "\n" + body)
        link = TASK_LINK.search(body)
        # Ordinary tasks need an identical canonical reference and no differing
        # discussion or assignment evidence. Never infer identity from price.
        linked = (link and not item["comments"] and not item["assignees"]
                  and "announcement" in title and item.get("author_association") in verify.ROLE)
        if report or linked:
            description = ANALYSIS.split(body, maxsplit=1)[0] if report else body
            description = " ".join(description.split())
            repo = item["html_url"].split("/issues/")[0].lower()
            key = (repo, title, description, item.get("actor_key"), item["author_association"],
                   tuple(sorted(label["name"] for label in item["labels"])))
            if description and verify.PRICE.search(title + " " + description) and key in seen:
                sample.reject("duplicate_announcement", item)
                continue
            seen.add(key)
        yield item
