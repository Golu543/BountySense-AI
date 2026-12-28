"""Offline checks with synthetic issues only."""
import pytest

from backend.app.services.opportunities import Profile, task_hits
from backend.tests.test_miner import Fake, issue
from backend.tests.test_phase101 import fake, scan, note


@pytest.mark.parametrize("body", [
    "The repository uses Python", "Environment: Python 3.13", "https://github.com/python/example",
    "Repository language: Python", "Tested with Python", "Run `python check.py`",
    "```python\nprint(1)\n```", "Python is only used for CI",
    "I ran the tool locally with Python 3.12", "<!-- Python -->",
])
def test_incidental(body):
    assert not task_hits("Fix the CSS\n" + body, ["python"])


def test_labels_do_not_prove_skill():
    assert not scan(fake(title="Update footer", labels=[{"name": "python"}]))["opportunities"]


def test_explicit_module_and_target():
    assert task_hits("**Module:** `src/parser.py`", ["python"]) == ["python"]
    assert task_hits("Implement the React view without changing Python", ["react", "python"]) == ["react"]
    assert task_hits("Port Python to Rust", ["python"]) == []


@pytest.mark.parametrize("title", ["Python bounty 125 USD", "Python bounty 1,250 USD"])
def test_title_suffix(title):
    row, = scan(fake(title=title, body=""))["opportunities"]
    assert row["reward"] == ("1250" if "," in title else "125")
    assert row["title"] == title and row["reward_source"] == issue()["html_url"]
    assert row["payment"] == "unverified"


@pytest.mark.parametrize("body", ["Bounty 125 USD if funded", "Reward 125 USD in credits",
                                  "Bounty 125 USD or 300 USD", "Bounty 125 USD already paid",
                                  "Bounty 125 USD paid in USDC", "Bounty 125 USD equivalent in SOL",
                                  "Paid subscription $125/month", "Bounty 125 USD?"])
def test_no_promotion(body):
    assert not scan(fake(body=body))["opportunities"]


@pytest.mark.parametrize("price", ["50-150 USD", "50 to 150 USD", "-150 USD",
                                   "100 USD per hour", "150 USD equivalent",
                                   "100 USD monthly subscription"])
def test_variable_title_is_not_a_fixed_offer(price):
    assert not scan(fake(title="Python bounty " + price, body=""))["opportunities"]


def test_noise_does_not_spend_review_slots():
    upstream = Fake(items=[
        issue(1, title="Python bounty proposal", author_association="NONE", body=""),
        issue(2, title="Python task", body="Bounty policy: not funded"),
        issue(3, title="Python daily digest", user={"login": "bot", "type": "Bot"}, body=""),
        issue(4, title="Python task", body="Bounty 125 USD")])
    data = scan(upstream, checks=1)
    assert data["coverage"]["pending"] == 0
    assert data["coverage"]["funnel"]["filtered"] == 3
    assert data["opportunities"][0]["url"].endswith("/4")
    assert len(upstream.timelines) == 1


def test_comment_offer_and_claim_are_still_checked():
    data = scan(fake(note(1, "Reward 125 USD"), body="", author_association="NONE"))
    assert data["opportunities"][0]["reward_source"].endswith("#issuecomment-1")
    assert not scan(fake(note(1, "/claim", "other", "NONE"), body="Reward 125 USD"))["opportunities"]


def test_scoped_queries():
    queries = Profile(skills=["python", "react", "typescript"]).queries()
    assert len(queries) == 3
    assert all("-label:zero-bounty" in q and "is:open" in q for q in queries)
    assert any("language:typescript" in q for q in queries)
    assert any('"react" in:title,body' in q and "label:bounty" in q for q in queries)


def test_page_progress_restart(tmp_path):
    import httpx

    upstream = Fake()

    def handler(request):
        if request.url.path == "/search/issues":
            n = int(request.url.params["page"])
            return httpx.Response(200, json=dict(items=[issue(n, title="Python work")],
                                  total_count=90, incomplete_results=False))
        return upstream(request)

    first, second = [scan(handler, db=tmp_path / "page.db")["coverage"] for _ in range(2)]
    assert first["page_review_complete"] and not first["complete"]
    assert first["more"] and first["next_page"] == second["page"] == 2
    assert second["page_review_complete"] and second["page_limit"] == 2
    assert second["more"] and second["next_page"] is None and not second["complete"]


def test_truncated_search_retries_same_page(tmp_path):
    import httpx

    pages = []

    def truncated(request):
        pages.append(request.url.params["page"])
        return httpx.Response(200, json=dict(items=[], total_count=64, incomplete_results=True))

    for _ in range(2):
        coverage = scan(truncated, db=tmp_path / "truncated.db")["coverage"]
        assert coverage["failures"] == ["incomplete GitHub search"]
        assert coverage["next_page"] is None and not coverage["complete"]
    assert pages == ["1"] * 6


def test_offline_matrix():
    from scripts.phase131_benchmark import offline
    assert offline() == 0
