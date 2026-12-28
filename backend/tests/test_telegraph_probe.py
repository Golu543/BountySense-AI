"""Synthetic MCP transcripts only. No process, socket or wallet access."""
import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest

from scripts import telegraph_probe as probe


def transcript(*frames):
    proc = Mock()
    proc.stdin.drain = AsyncMock()
    proc.stdout.readline = AsyncMock(side_effect=[
        json.dumps(frame).encode() + b"\n" for frame in frames
    ])
    return proc


def response(number, **result):
    return dict(jsonrpc="2.0", id=number, result=result)


@pytest.fixture
def metadata():
    return dict(intent="WEB_SEARCH_GENERAL", kind="judgment",
                params=[dict(name="query", type="string", required=True)],
                answer_fields=[dict(name=name, type=kind) for name, kind in
                               [("brief", "string"), ("answer", "string"), ("sources", "list")]])


def test_only_free_lookup(metadata):
    proc = transcript(
        response(1, protocolVersion="2025-06-18", capabilities={"tools": {}}),
        dict(jsonrpc="2.0", method="notifications/tools/list_changed"),
        response(2, tools=[dict(name="telegraph_ask"), dict(name="telegraph_intent")]),
        response(3, content=[dict(type="text", text=json.dumps(metadata))]),
    )
    asyncio.run(probe.inspect_server(proc))
    sent = [json.loads(call.args[0]) for call in proc.stdin.write.call_args_list]
    assert [m["method"] for m in sent] == [
        "initialize", "notifications/initialized", "tools/list", "tools/call"]
    assert "id" not in sent[1]
    assert sent[-1]["params"] == {
        "name": "telegraph_intent", "arguments": {"intent": "WEB_SEARCH_GENERAL"}}


@pytest.mark.parametrize("change", [
    {"intent": "WEB_SEARCH"}, {"params": []}, {"kind": "unknown"},
    {"answer_fields": [{"name": "sources", "type": "string"}]}, {"params": [None]},
])
def test_contract_drift(metadata, change):
    with pytest.raises(probe.ProbeError):
        probe.check_contract(json.dumps(metadata | change))


@pytest.mark.parametrize("frame", [
    [], response(2), {"jsonrpc": "2.0", "id": 1, "error": {"message": "private"}},
])
def test_bad_responses(frame):
    with pytest.raises(probe.ProbeError) as exc:
        asyncio.run(probe.exchange(transcript(frame), "initialize", {}, 1))
    assert "private" not in str(exc.value)


def test_rate_limit_no_retry():
    proc = transcript(response(3, isError=True, content=[{"text": "HTTP 429"}]))
    with pytest.raises(probe.ProbeError, match="Rate limited"):
        asyncio.run(probe.exchange(proc, "tools/call", {}, 3))
    proc.stdin.write.assert_called_once()


def test_timeout(monkeypatch):
    timeout = asyncio.timeout
    monkeypatch.setattr(asyncio, "timeout", lambda _: timeout(0))
    proc = transcript()
    proc.stdout.readline = lambda: asyncio.sleep(1)
    with pytest.raises(TimeoutError):
        asyncio.run(probe.exchange(proc, "initialize", {}, 1))


def test_refuse_setup_command():
    with pytest.raises(probe.ProbeError):
        probe.command(dict(type="stdio", command="npx", args=["-y", probe.PACKAGE, "setup"]))
