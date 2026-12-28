import pytest
from backend.app.integrations.github.verify import audit
from backend.app.services.rank import rank, skill_hits


def row(n=1, **kw):
    data = audit(
        dict(
            id=n,
            title="Python pytest fix",
            state="open",
            comments=0,
            body="Bounty: $100",
            html_url=f"https://github.com/demo/app/issues/{n}",
            author_association="MEMBER",
            user=dict(type="User", login="dev"),
        ),
        [],
    )
    return {**data, **kw}


def run(*rows):
    return rank({"results": rows})


def test_end_to_end():
    r = run(row())["ranked"][0]
    assert r["priority"] == 95 and r["payment"] == "unverified"
    assert r["source"] == r["url"] and r["eligibility"] == "unknown"


@pytest.mark.parametrize(
    "change",
    [
        {"status": "unclear_or_conflicting"},
        {"timeline_complete": False},
        {"evidence": []},
        {"open_prs_seen": None},
        {"title_amounts": ["500"]},
        {"linked_prs": {"a": "unknown"}},
        {"status": "assigned_review"},
        {"url": "https://fake.invalid/team/app/issues/1"},
    ],
)
def test_gate(change):
    assert run(row(**change))["ranked"] == []


def test_wrong_citation():
    r = row()
    r["evidence"][0]["url"] += "0"
    assert run(r)["held"][0]["reason"] == "missing_citation"


def test_negative():
    r = row()
    r["evidence"].append({"kind": "restriction_or_unpaid"})
    assert not run(r)["ranked"]


def test_activity():
    result = run(row(1, open_prs_seen=2), row(2, proposal_signals=1), row(3))
    assert [r["priority"] for r in result["ranked"]] == [95, 90, 75]


def test_custom():
    assert skill_hits("ReactJS and C++ and Node.js", ["react", "C++", "Node.js"]) == [
        "c++",
        "node.js",
    ]


def test_duplicate():
    with pytest.raises(ValueError):
        run(row(), row())


def test_empty():
    assert run()["ranked_count"] == 0


def test_warning():
    assert rank({"results": [], "warnings": ["partial"]})["warnings"] == ["partial"]
