from types import SimpleNamespace
import pytest
from backend.app.integrations.github.discovery import classify, discover


def sample(title="Bounty $100 fix parser", **kw):
    return dict(id=1, state="open", title=title, html_url="https://github.com/demo/core/issues/1", **kw)


@pytest.mark.parametrize("title,reason", [
    ("[Bounty $50] fix parsing", "manual_review"),
    ("Bounty US$500", "manual_review"),
    ("Bounty $0", "unpaid_signal"),
    ("[Bounty Proposal] $100", "proposal_or_claim"),
    ("[Bounty $50] someone/project#3", "possible_repost"),
    ("Bounty $7.47274e+51", "unclear_amount"),
    ("Bounty $1,200", "outside_range"),
    ("Bounty $5", "outside_range"),
    ("Bounty $100-$200", "unclear_amount"),
    ("Bounty up to $200", "unclear_amount"),
    ("Bounty TBD", "unclear_amount"),
])
def test_title(title, reason):
    result = classify(sample(title))
    assert result["reason"] == reason
    assert result["payment"] == "unverified"


@pytest.mark.parametrize("extra,reason", [
    (dict(body="Compensation: none"), "unpaid_signal"),
    (dict(body="External contributors are not eligible"), "restricted"),
    (dict(assignees=[{}]), "assigned_review"),
    (dict(pull_request={}), "not_open_issue"),
    (dict(labels=[{"name":"zero-bounty"}]), "unpaid_signal"),
])
def test_metadata(extra, reason):
    assert classify(sample(**extra))["reason"] == reason


def test_pages():
    def fetch(url, **kwargs):
        p = kwargs["params"]
        assert "in:title" in p["q"]
        items = [dict(sample(), id=i) for i in range(50)] if p["page"]==1 else [sample()]
        return SimpleNamespace(status_code=200, json=lambda:dict(items=items,incomplete_results=True))
    data = discover(pages=2, fetch=fetch, title_search=True)
    assert data["scanned"] == 50 and len(data["warnings"]) == 2
    assert data["candidates"][0]["competing_prs"] is None


@pytest.mark.parametrize("status", [403,429,500])
def test_error(status):
    with pytest.raises(RuntimeError):
        discover(fetch=lambda *a,**k:SimpleNamespace(status_code=status))


def test_query_validation():
    with pytest.raises(ValueError):
        discover(language="Python repo:test/project")
