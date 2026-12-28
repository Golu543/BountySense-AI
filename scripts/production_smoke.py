"""Exercise the built dashboard over loopback using a disposable, offline upstream."""
import argparse
import os
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import time

import httpx
import uvicorn


def check(origin):
    with httpx.Client(base_url=origin, trust_env=False, timeout=8) as client:
        for path in ("/", "/discover", "/saved", "/history", "/analytics", "/settings", "/evidence"):
            response = client.get(path)
            assert response.status_code == 200 and 'id="root"' in response.text
            assert response.headers["x-content-type-options"] == "nosniff"
            assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        assert client.get("/health").json()["status"] == "ok"
        assert client.get("/api/ready").json()["status"] == "ready"
        assert client.get("/v1/demo").json()["mode"] == "synthetic"
        for path in ("/api/unknown", "/miner/v1/unknown", "/docs", "/diagnostics"):
            result = client.get(path)
            assert result.status_code == 404 and result.json()["detail"]
        for path in ("/miner/v1/search", "/api/v3/opportunities"):
            assert client.post(path, json={}).status_code == 422
        answer = client.post("/miner/v1/search", json={"query": "Python bounties"}).json()
        assert set(answer) == {"brief", "sources", "answer"} and len(answer["brief"]) <= 80
        data = client.post("/api/v3/opportunities", json={"skills": ["python"]}).json()
        row, = data["opportunities"]
        assert row["payment"] == "unverified" and row["title"] == "Python smoke fixture"
        assert row["url"] in answer["sources"] and row["reward_source"] in row["evidence_sources"]
        print("Combined HTTP checks passed with synthetic GitHub responses.")


def main(browser):
    with TemporaryDirectory() as directory:
        os.environ.pop("GITHUB_TOKEN", None)
        os.environ.update(BOUNTYSENSE_DB=str(Path(directory) / "smoke.sqlite3"),
                          BOUNTYSENSE_HOSTS="127.0.0.1", BOUNTYSENSE_SEARCH_RPM="6",
                          BOUNTYSENSE_DOCS="0", BOUNTYSENSE_ADOPT_V2="0")
        from backend.app.api import production, miner
        from backend.tests.test_miner import Fake, issue

        fixture = Fake(items=[issue(title="Python smoke fixture")])
        miner.provider.github.transport = httpx.MockTransport(fixture)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
            server = uvicorn.Server(uvicorn.Config(production.create_app(), access_log=False,
                                                   proxy_headers=False, log_level="error", ws="none"))
            thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
            thread.start()
            try:
                for _ in range(200):
                    if server.started:
                        break
                    time.sleep(0.05)
                assert server.started
                check(origin)
                if browser:
                    subprocess.run(["node", "scripts/smoke.mjs"], check=True, timeout=90,
                                   cwd=Path(__file__).resolve().parents[1] / "frontend",
                                   env={**os.environ, "SMOKE_ORIGIN": origin})
            finally:
                server.should_exit = True
                thread.join(10)
                assert not thread.is_alive()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", action="store_true", help="Also check the dashboard in installed Chrome")
    main(parser.parse_args().browser)
