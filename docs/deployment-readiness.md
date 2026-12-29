# Phase 12.1 · Deployment readiness

**Local combined service verified. Public deployment on hold.** The results below describe local validation of the single-service application.

## Publication review

Only reviewed application files, fixtures and documentation belong in a release. Keep local environment files, database files, logs, editor settings, private exports and Git metadata out of release archives. Recheck screenshots and commit identities before every release.

## What changed

| Files | Purpose |
| --- | --- |
| `backend/app/api/production.py` | Single-worker launcher, explicit routes, request protections, static assets |
| `backend/tests/test_production.py`, `scripts/production_smoke.py` | Isolated regression suite and loopback HTTP harness |
| `frontend/scripts/smoke.mjs`, `frontend/src/model.ts` | Loopback origin selection, refresh checks, CSP-compatible Zod validation |
| `backend/requirements.txt`, `backend/requirements-dev.txt` | Pinned runtime and test environments |
| `Dockerfile`, `.dockerignore`, `compose.yaml` | Multi-stage build, narrow file selection, non-root container and persistent data |
| `.env.example`, `.gitignore` | Safe settings template and publication exclusions |
| `.github/workflows/ci.yml` | Read-only checkout, tests, benchmarks, build and local Compose checks |
| `README.md`, `docs/deployment-readiness.md` | Setup, walkthrough, evidence policy and operations |

## Operating model

Use `python -m backend.app.api.production` from the repository root. This loads the built dashboard and runs one Uvicorn worker. A missing build fails startup. The existing development entry points stay independent. Native API paths and same-origin `/api` aliases share handlers and budgets. Only the seven known React paths return the HTML shell. Assets come from `/assets` and `/mark.svg`. Invalid API routes return JSON. Documentation endpoints are disabled by default. Production never mounts diagnostics, even when development diagnostics are enabled.

The release label and the older endpoint versions have different scopes. The combined OpenAPI schema reports 0.10.0. Health retains the existing v0.5.0 service version and readiness retains the v0.9.0 miner version. The legacy requirements file remains for older entry points.

### Environment

Shell settings are read at process startup. Python does not automatically load a local environment file. Compose uses its normal interpolation rules. The example file is optional. Do not include real values in version control, screenshots, build arguments, command history or CI output.

| Variable | Default and intended use |
| --- | --- |
| `PORT` | 8000, accepted range 1–65535. Prefer a non-privileged port in Docker. |
| `BOUNTYSENSE_BIND` | 127.0.0.1 locally. Docker binds 0.0.0.0 inside the container and Compose publishes to host loopback. |
| `BOUNTYSENSE_HOSTS` | localhost,127.0.0.1. Supply exact comma-separated DNS names or IPv4 addresses without schemes, ports or wildcards. Keep a local name when testing via loopback. |
| `BOUNTYSENSE_DB` | Repository-local .bountysense/public.sqlite3 if unset. Use a fresh path for tests. Docker uses /data/public.sqlite3 in a named volume. |
| `BOUNTYSENSE_SEARCH_RPM` | 6 POST attempts per rolling minute across all search routes and aliases, configurable from 1 to 60. Invalid attempts can consume slots. |
| `BOUNTYSENSE_DOCS` | Set to 1 for local route index at /docs and schema at /openapi.json. No third-party scripts. |
| `BOUNTYSENSE_CHECKS` | 4 timeline checks per bounded miner pass, range 1–10. |
| `BOUNTYSENSE_PAGES` | 2 discovery pages, range 1–3. |
| `BOUNTYSENSE_TTL` | 600 seconds for cached miner evidence, range 1–3600. Saved browser freshness uses its own ten-minute threshold. |
| `GITHUB_TOKEN` | Optional, server only. Omit for anonymous access. Use runtime secret injection if needed. |
| `BOUNTYSENSE_DIAGNOSTICS` | Off. Development-only loopback diagnostics. |
| `BOUNTYSENSE_ADOPT_V2` | Off. Explicit legacy database adoption only after a verified backup. Keep disabled for a fresh deployment. |
| `BOUNTYSENSE_API_URL` | Vite proxy target, default http://127.0.0.1:8002. Unused by the compiled application. |
| `SMOKE_ORIGIN` | Optional loopback target for the Chrome check. The production harness supplies its ephemeral port. |

### Windows PowerShell 5.1

From the project root, install and verify in an isolated environment. Change the virtual environment name if it already belongs to another installation.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
$env:BOUNTYSENSE_DB = Join-Path ([IO.Path]::GetTempPath()) ("phase12-" + [guid]::NewGuid().ToString("N") + ".sqlite3")
.\.venv\Scripts\python.exe -m pytest backend/tests -q
.\.venv\Scripts\python.exe -m scripts.phase8_benchmark
.\.venv\Scripts\python.exe -m scripts.phase9_benchmark
.\.venv\Scripts\python.exe -m scripts.phase10_benchmark
Push-Location frontend
npm.cmd ci
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run test
npm.cmd run build
Pop-Location
.\.venv\Scripts\python.exe -m scripts.production_smoke --browser
git diff --check
$env:PORT = "8000"
.\.venv\Scripts\python.exe -m backend.app.api.production
```

Chrome is needed only for `--browser`. The harness starts and stops its own temporary server. Use Ctrl+C for the final interactive server. For normal development and Docker commands, see the [README](../README.md).

## Security and operational limits

- The launcher ignores forwarded addresses, disables access logging and caps concurrency at 32. The existing application permits one expensive scan at a time. All search endpoints share one in-process request window. A restart resets this window. Upstream budget and cooldown accounting stays in SQLite.
- HTTP bodies are limited to 16 KiB including chunked transfers. Reading the body has a ten-second timeout. POST searches require application/json and reject cross-site browser submissions. Same-origin operation needs no permissive CORS middleware. The API remains callable by non-browser clients.
- Errors omit raw validation inputs and unexpected exception details. Application logs use generated request IDs, status and timing. Never enable verbose upstream logging publicly. Inspect ingress and platform logs separately.
- Responses include a self-only default content policy, frame and object restrictions, no-referrer, nosniff, limited device permissions and no-store. Inline styles support React charts. Dynamic script evaluation is disabled. Transport-level errors generated before the application can have different headers.
- Use a TLS reverse proxy that validates the public hostname, forwards a configured Host, strips incoming forwarding headers and enforces its own authentication, connection limits and fair-use policy. Configure HTTPS redirects and HSTS there. Keep the app port private. Protect search capacity against one client consuming the shared allowance.
- Run a single service instance on a local filesystem with SQLite locking. The database directory must be writable by UID/GID 10001 in Docker. Do not scale workers or share the file over a network mount. Back up with SQLite's backup facility or while stopped, test restoration on an isolated copy and check disk usage. Use a graceful stop longer than the server's 45-second timeout. Review long-running legacy searches separately.

## Railway persistent SQLite (Phase 14.19.2)

Use the Dockerfile build and leave the custom start command **empty**. Keep the image
default user 10001:10001 and the local Compose configuration unchanged. The following
settings apply only to a dedicated root-owned [Railway volume](https://docs.railway.com/volumes/reference).
A [start command override](https://docs.railway.com/deployments/start-command) can bypass the launcher.

| Setting | Value |
|---|---|
| Volume mount path | `/data` on the web service, one replica, one worker |
| `RAILWAY_RUN_UID` | `0` for the launcher only |
| `BOUNTYSENSE_DB` | `/data/bountysense/public.sqlite3` |
| `BOUNTYSENSE_BIND` | `0.0.0.0` (image default) |
| `PORT` | Use the Railway-provided value. Route the public domain to that port. |
| `BOUNTYSENSE_HOSTS` | `loving-magic-production.up.railway.app,healthcheck.railway.app,localhost,127.0.0.1` |
| [Healthcheck](https://docs.railway.com/deployments/healthchecks) | `/health`, then verify `/ready` separately |
| [RAILWAY_DEPLOYMENT_DRAINING_SECONDS](https://docs.railway.com/variables/reference) | `55` |

Apply the volume, settings and launcher-capable image together. Never set UID 0
on an older image. A UID override also affects other commands run in the container.
Do not use an alternate server command or run maintenance jobs as root.

The isolated launcher requires a real Linux mount visible at /data in /proc/self/mountinfo.
The mount root must be root-owned, readable and searchable by 10001, with the
other execute bit set and no group or other write permission (tested with 0755).
Both starting identities require the mount for the exact persistent path. Only
UID 0 can prepare a missing child and needs permission to chown it and drop
groups, GID and UID. UID 10001 requires an already prepared child. It never changes the mount root,
existing directories or files. The child must be a real 0700 directory owned by
10001:10001. The launcher replaces itself with setpriv and then the application
under 10001:10001 with no new privileges. SQLite initialization precedes HTTP
startup. A failed check stops the process. Investigate mount location, ownership,
capacity, schema and capabilities instead of broadening permissions.

### Database acceptance and deliberate migration

- Keep `BOUNTYSENSE_ADOPT_V2` unset. The separate opt-in for an untagged
  legacy v2 layout does not authorize v1 migration. A recognized current
  database opens unchanged. Existing files receive a read-only schema check.
- Fresh means no database and no SQLite journal, WAL or SHM files. Empty files,
  orphan sidecars, unrecognized schemas and v1 databases stop startup. Preserve
  failed storage for inspection. Do not remove sidecars to force startup.
- For a recognized BountySense v1 database, stop writers and make a consistent
  SQLite backup first. Keep an untouched backup off-volume and test restoration.
  **Migration clears the cache** and advances the schema to v2. Run only after
  authorizing that change, as a non-root user in the matching project checkout,
  on a separate restored working copy in a private directory. For example:

  ```sh
  python -c "from backend.app.integrations.github.storage import migrate_v1; migrate_v1('/work/restore.sqlite3')"
  ```

  This explicit offline operation requires an existing, recognized v1 file.
  Check `PRAGMA integrity_check` returns `ok`, `PRAGMA user_version` returns 2,
  and verify quota, history and revision records before restoring the migrated
  copy. Do not use this command as a service start or build command. For rollback
  restore the untouched original backup with a compatible image, never change
  the version number by hand.

### Migration and rollback

1. Plan downtime for volume redeployments. Before replacing the current service,
   quiesce writes and take a consistent SQLite backup outside the ephemeral
   filesystem. Check integrity on an isolated restored copy. Mounting /data
   hides existing image files and does not copy earlier deployment state.
   Starting empty loses cached reviews, history, revision guards and cooldowns.
   Respect outstanding upstream reset windows before resuming searches.
2. Prefer a fresh dedicated volume. To restore existing data, prepare the
   private child with the exact ownership above and restore a consistent backup
   as 10001 with mode 0600 while the service is stopped. Do not copy an active
   database without its journal state. The launcher refuses a legacy
   /data/public.sqlite3 at the mount root and does not migrate it.
3. Verify /health and /ready, PID 1 identity, SQLite integrity and a known
   non-sensitive record across a controlled redeploy. Health alone does not
   demonstrate persistence. Back up the volume before any rollback.
4. If startup fails, keep the volume intact and stop writes. Prefer reverting
   to a compatible launcher image with the same path. For a pre-launcher image,
   remove the UID override and restore the previous start settings and database
   path together. Detach the volume without deleting it if reverting to ephemeral
   storage. Restore the verified backup to storage writable by 10001 before
   serving traffic. Never run two writers or assume rollback restores data.

Local Docker checks used disposable volumes only. Railway mount permissions,
capabilities, filesystem locking and actual persistence still require verification
on that platform.

## Validation record

| Check | Local result |
| --- | --- |
| Python 3.13 regression suite | 491 passed, including 458 existing tests and 33 production regressions |
| Frontend | Clean npm install, lint, strict typecheck, 30 tests and production build passed |
| Offline benchmarks | Phase 8 had 38 correct routes with zero failures. Phase 9 had 36 cases with zero mismatches. Phase 10 passed 10 original cases and three transition cases and detected 11 mutations. |
| Combined service | HTTP checks passed for seven SPA routes, health, readiness, demo, both search contracts with synthetic GitHub data, malformed inputs, unknown API paths and headers |
| Chrome | 1440, 390 and 320 px passed. Direct Discover reload, static assets, notes, export, analytics and Demo/Live separation worked. No unexpected requests or browser errors on the final run. |
| Production launcher | Separate loopback process verified configurable port, static icon, JSON 404s, docs and diagnostics restrictions, response headers and log marker redaction |
| Docker and CI | Local Linux image build, health, Chrome checks, shutdown, restart and recreation passed. Hosted Actions execution remains unverified. |

### Independent Docker validation

Docker Desktop reported Linux Engine 29.10.2 and Compose v5.8.1. The run used an unused project name, a fresh named reviews volume, a blank GitHub token, disabled automatic environment file loading and 127.0.0.1:18641. No other Docker project or volume was targeted.

| Operation | Observed result |
| --- | --- |
| `docker compose config --quiet` and `docker compose build` with an isolated project | Both exited 0. |
| BuildKit context inspection | A network-disabled build step compared a read-only context mount against the expected source manifest. Exactly 46 files matched, with zero missing and zero extra. No Git metadata, local environment files, databases, virtual environments, editor files, host build output or unrelated directories appeared. This checks this checkout. Recheck future files under the allowed source globs. |
| `up --no-build --wait` | Healthy with UID and GID 10001, read-only root filesystem, all capabilities dropped and no-new-privileges enabled. Only the loopback port was published. |
| Published HTTP routes | Health, readiness, synthetic demo, seven React routes, script, CSS and SVG requests returned 200 with security headers. Unknown API routes, diagnostics, docs and environment-file requests returned JSON 404. Invalid host, cross-site, oversized, unsupported media, validation and rate-limit checks returned 400, 403, 413, 415, 422 and 429 respectively. The limiter supplied Retry-After and health remained accessible. |
| Chrome against Docker | The frontend smoke script used the loopback container origin. Direct Discover reload, mode separation, notes, export and analytics passed at desktop and mobile widths with no unexpected requests or browser errors. |
| SQLite and lifecycle | The non-root process wrote a synthetic cache entry through the application store. Stop logged application shutdown complete and exited 0. Start returned the same container to healthy status. Forced recreation replaced the container on the same named volume. Both subsequent reads recovered the marker and passed SQLite integrity checks. Health and readiness passed after recreation. |
| Image-only checks | With a temporary database and mock GitHub transport, separate in-container ASGI calls returned 200 for the miner and structured searches. The response contract, source attribution and unverified payment flag passed. pip check reported no broken requirements and disabled its unwritable cache. |

The replacement container was stopped gracefully after testing, with exit code 0. Its image, stopped container, network and test volume were retained. No cleanup or prune ran. The run did not exercise live bounty discovery, real payments, public ingress or load handling.

### Dependency review

The existing npm lockfile uses public registry URLs and integrity metadata. npm audit reported zero known findings in the inspected dependency tree. Pinned Python versions were checked against the [PyPI release JSON API](https://docs.pypi.org/api/json/). No active advisories were listed for the versions inspected. A clean Python environment passed pip check. A Linux x64 Python 3.13 binary-wheel resolver dry run succeeded. These are point-in-time checks. They cannot establish the absence of vulnerabilities.

npm warned that ESLint 9.39.5 is out of support. Rollup reported two non-blocking Zod annotation warnings. No forced upgrades were applied. Plan a separate supported lint-tool migration. The Python pins are version-based without wheel hashes. Container base tags are mutable and image contents remain unaudited. Recheck [npm advisories](https://docs.npmjs.com/cli/v11/commands/npm-audit/), Python advisories and base images before publishing an artifact.

## Release decision

**Public production deployment — NO-GO.** Review image vulnerabilities and dependency advisories, run hosted CI, configure the actual domain, TLS, access controls and request limits, test independent backup restoration and verify live quota behavior under expected traffic. The synthetic smoke test establishes API wiring only. It does not establish current bounty availability, network qualification or payment.
