"""Standalone stdio check. No account, wallet, setup or paid tool calls."""
import asyncio
import json
import os
from pathlib import Path
import re
import shutil
import sys

PACKAGE = "@telegraphprotocol/telegraph-protocol-mcp@2.4.4"
CONFIG = Path(__file__).resolve().parents[1] / ".vscode" / "mcp.json"
INTENT = "WEB_SEARCH_GENERAL"


class ProbeError(Exception):
    pass


def command(config):
    # Never execute an arbitrary command supplied by workspace settings.
    expected = {"type": "stdio", "command": "npx", "args": ["-y", PACKAGE]}
    if config != expected:
        raise ProbeError("Unexpected Telegraph launch configuration")
    executable = shutil.which("npx.cmd" if os.name == "nt" else "npx")
    if not executable:
        raise ProbeError("npx missing from PATH")
    return [executable, *expected["args"]]


async def exchange(proc, method, params, number=None):
    message = dict(jsonrpc="2.0", method=method, params=params)
    if number is not None:
        message["id"] = number
    async with asyncio.timeout(120 if number == 1 else 30):
        proc.stdin.write(json.dumps(message).encode() + b"\n")
        await proc.stdin.drain()
        if number is None:
            return
        while True:
            line = await proc.stdout.readline()
            if not line:
                raise ProbeError("Server closed stdout")
            reply = json.loads(line)
            if not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0":
                raise ProbeError("Malformed JSON-RPC")
            if "id" not in reply and str(reply.get("method")).startswith("notifications/"):
                continue
            if type(reply.get("id")) is not int or reply["id"] != number:
                raise ProbeError("Unexpected response ID")
            result = reply.get("result")
            if "error" in reply or not isinstance(result, dict) or result.get("isError"):
                # Do not relay raw server errors, environment values or stderr.
                if re.search(r"\b429\b|rate.limit", line.decode(), re.I):
                    raise ProbeError("Rate limited. Retry later")
                raise ProbeError(f"{method} failed or returned malformed data")
            return result


def check_contract(body):
    metadata = json.loads(body)
    if not isinstance(metadata, dict) or metadata.get("intent") != INTENT or metadata.get("kind") != "judgment":
        raise ProbeError("Unexpected intent or evaluation kind")
    params = metadata.get("params")
    fields = metadata.get("answer_fields")
    if not isinstance(params, list) or not isinstance(fields, list) or not all(
        isinstance(item, dict) for item in params + fields
    ):
        raise ProbeError("Malformed intent schema")
    if len(params) != 1 or params[0].get("name") != "query" or (
        params[0].get("type") != "string" or params[0].get("required") is not True
    ):
        raise ProbeError("Unexpected input contract")
    expected = {"answer": "string", "sources": "list", "brief": "string"}
    if len(fields) != len(expected) or {f.get("name"): f.get("type") for f in fields} != expected:
        raise ProbeError("Unexpected answer contract")
    return metadata


async def inspect_server(proc):
    init = await exchange(proc, "initialize", {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "bountysense-probe", "version": "0.5.0"},
    }, 1)
    if init.get("protocolVersion") != "2025-06-18" or not isinstance(
        init["capabilities"]["tools"], dict
    ):
        raise ProbeError("Unsupported protocol or missing tools capability")
    print("Initialized", init["protocolVersion"], flush=True)
    await exchange(proc, "notifications/initialized", {})
    listing = await exchange(proc, "tools/list", {}, 2)
    names = [item["name"] for item in listing["tools"]]
    if listing.get("nextCursor") or not all(re.fullmatch("telegraph_[a-z_]+", n) for n in names):
        raise ProbeError("Incomplete or unexpected tool list")
    print("Advertised tools", *names, flush=True)
    if "telegraph_intent" not in names:
        raise ProbeError("Free intent lookup unavailable")
    result = await exchange(proc, "tools/call", {
        "name": "telegraph_intent", "arguments": {"intent": INTENT},
    }, 3)
    body = "\n".join(c["text"] for c in result["content"] if c["type"] == "text")
    metadata = check_contract(body)
    print(INTENT, "judgment | query:string -> answer:string, sources:list, brief:string")
    if type(metadata.get("miners")) is int:
        print("Reported miners", metadata["miners"])


async def main():
    config = json.loads(CONFIG.read_text(encoding="utf-8-sig"))["servers"]["telegraph"]
    allowed = {"systemroot", "comspec", "path", "pathext", "home", "userprofile",
               "appdata", "localappdata", "temp", "tmp", "windir"}
    env = {k: v for k, v in os.environ.items() if k.lower() in allowed}
    env["npm_config_ignore_scripts"] = "true"
    proc = await asyncio.create_subprocess_exec(
        *command(config), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, env=env, limit=1024 * 1024)
    try:
        await inspect_server(proc)
    finally:
        proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except TimeoutError:
            proc.kill()
            await proc.wait()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except ProbeError as exc:
        sys.exit(str(exc))
    except TimeoutError:
        sys.exit("MCP timeout")
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        sys.exit("MCP launch failed or invalid data received")
