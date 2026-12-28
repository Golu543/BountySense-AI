# Phase 11 · BountySense AI dashboard

Local demo for the FastAPI v0.9.0 backend. The frontend is a standalone project in `frontend/`. No backend edits, accounts, wallets, registration or API keys are needed for the demo.

![Live onboarding with no searches](screenshots/overview.png)

## Start on Windows PowerShell 5.1

Use the repository root in two terminals. Tested with the project's Python 3.13 environment, Node 24.11.1 and npm 11.6.2. The commands assume an existing backend venv with the project dependencies. Use a new disposable SQLite path each time to keep existing databases untouched.

**Terminal 1 · FastAPI**

```powershell
$env:BOUNTYSENSE_DB = Join-Path ([IO.Path]::GetTempPath()) ("bountysense-ui-" + [guid]::NewGuid().ToString("N") + ".sqlite3")
.\venv\Scripts\python.exe -m uvicorn backend.app.api.miner:app --host 127.0.0.1 --port 8002
```

**Terminal 2 · Vite**

```powershell
Set-Location .\frontend
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [the local dashboard](http://127.0.0.1:5173). Stop each process with Ctrl+C. The temporary path above leaves the demo database in the OS temp directory. Keep the same path across backend restarts only if you want to reuse that session's cache.

### Connection settings

Vite reads the optional `BOUNTYSENSE_API_URL` from the frontend process or `frontend/.env.local`. The default is `http://127.0.0.1:8002`. Set it to a trusted HTTP(S) origin without a path, embedded credentials, query or fragment. Restart Vite after changes. Never place secrets in frontend settings. The browser uses same-origin `/api` requests. The dev and preview proxies strip that prefix for the routes below and `/health`. Diagnostics and legacy search routes are outside this proxy. No CORS changes are needed.

| Backend route | Dashboard behavior |
| --- | --- |
| GET /ready | Initial status and manual refresh. A cooldown or degraded status can limit discovery. |
| GET /v1/demo | Explicit Demo entry and subsequent demo searches. The banner stays visible throughout Demo. |
| POST /miner/v1/search | One query string in a JSON object. The answer, brief and linked sources are displayed as returned. No card or funnel counts are inferred from prose. |
| POST /v3/opportunities | Structured skills, numeric USD bounds, difficulty, competition and limit. Returns ranked rows, held rows, board references and coverage. The machine learning shortcut uses this route because the miner grammar lacks that skill. |

## Walkthrough

1. Start in Live with a readiness check. A blank overview uses dashes until a structured snapshot exists. Avoid submitting Live searches during a synthetic presentation.
2. Choose **Demo mode**. The current backend fixture gives three synthetic examples, two ranked and one held. Select **Discover** and switch between grid and list. Sort by reward. Select cards and export JSON. The file includes the mode, timestamp and selected visible rows. Notes are excluded.
3. Open **View details** for the Python example. Check the score breakdown, source role and unverified payment warning. Save the item, add a note, save the note and press Escape. Find the saved snapshot in **Saved**.
4. Open **Held** or **Evidence explorer** to review the ambiguous Python parser example. No demo links open real issues.
5. In **Structured discovery filters**, select React, set USD 50–500 and choose Beginner. Run the search. Compare scans in **Analytics** using the snapshot selector. Repeat a search in **Search history**, or confirm clearing the history. **Settings** controls preferred skills and the theme.
6. **Exit demo** returns to the separate Live workspace. Only explicit user actions submit Live searches. Try “Find Python bounties above $100” for a miner answer when public network access is appropriate. Use structured discovery for detailed evidence. A valid response may contain zero leads.

[Demo overview](screenshots/demo.png) · [Discover](screenshots/discover.png) · [Evidence drawer](screenshots/evidence.png) · [Analytics](screenshots/analytics.png) · [Light theme](screenshots/light.png) · [Mobile](screenshots/mobile.png)

## Architecture and evidence

- React 19, strict TypeScript, React Router and TanStack Query handle navigation, readiness and search lifecycles. `main.tsx` supplies the error boundary. `App.tsx` remounts the workspace on mode changes. `useWorkspace.ts` cancels pending requests, ignores superseded responses and handles versioned storage.
- `model.ts` and `api.ts` validate inputs, response shapes, coverage arithmetic and ranked evidence. GET requests time out after 6 seconds and searches after 40 seconds. Requests never automatically retry. The manual retry button observes numeric Retry-After delays. Cancellation stops browser waiting. A backend worker can remain busy until completion.
- `Search.tsx` uses React Hook Form and Zod for the v3 profile. `Overview.tsx`, `Opportunities.tsx` and lazy-loaded `Analytics.tsx` consume validated data. The verification rate divides fully verified issues by discovered issues. Pending is already included in the backend's incomplete aggregate, so the separate incomplete indicator uses the funnel's exclusive count. Ranked totals may exceed returned cards because of the result limit. Rejections and skill counts are separate from the funnel. Each trend point represents one scan and can include repeated issues.
- Tailwind, theme variables, locally bundled Inter, Lucide, original SVG artwork and a shadcn-style sheet built directly on Radix Dialog provide the UI. The interactive Recharts trend includes an accessible text equivalent. Titles and evidence use text rendering. External links require allowlisted HTTPS hosts and open with opener and referrer protection.
- `demo.ts` maps the backend's small v1 synthetic fixture into the card UI. Demo difficulty, held metadata, competition defaults, risk guidance, filtered counts and availability labels are illustrative. Demo scores use the fixture's scoring system. No real verification time is assigned to demo cards. The demo parser is a limited local filter. It does not run the live ranking pipeline.
- `bountysense.v1.` local storage separates Live and Demo history (40 successful entries per mode) and saved snapshots (100 per mode). Preferences are shared. Reload starts in Live. History keeps requests and coverage, while unsaved rows and miner answers are transient. A saved snapshot retains its original timestamp. The UI flags missing, future or ten-minute-old checks as stale. Recheck the issue before contributing. Browser storage is unencrypted and device-local. Credential-pattern checks are best effort. Never enter secrets in queries or notes.

## Verification

From the repository root in a separate terminal with both servers running for the smoke check, run the following.

```powershell
$env:BOUNTYSENSE_DB = Join-Path ([IO.Path]::GetTempPath()) ("bountysense-tests-" + [guid]::NewGuid().ToString("N") + ".sqlite3")
.\venv\Scripts\python.exe -m pytest backend/tests -q
Set-Location .\frontend
npm.cmd run build
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run test
npm.cmd run smoke
# Optional refresh of the seven documentation images
npm.cmd run smoke -- --screenshots
```

Vitest runs once using jsdom, mocked fetch and React Testing Library. The separate smoke check uses Playwright Core with installed Chrome and an isolated profile. It allows only local GETs and limits API requests to readiness and demo. It checks navigation, note persistence, export, the chart, theme switching, workspace separation, browser errors and page width at 1440, 390 and 320 pixels.

## Validation scope and release boundaries

Additional local checks confirmed that empty JSON sent through the dev proxy returned HTTP 422 with `invalid_request` on the miner route and `invalid_profile` on v3. A separate Vite preview of the production build rendered the demo, filtered to one beginner React result and loaded the trend chart without browser errors. Rollup emitted two non-blocking annotation warnings from Zod during bundling.

The backend regression suite passed all 433 tests. All 24 frontend tests passed. The production build, lint, strict typecheck and Chrome smoke check passed. Browser testing covered the real local readiness and demo responses. Successful Live search responses in the frontend tests were mocked. No paid service or live GitHub search was used. Screenshots show local onboarding or explicitly synthetic data.

Ready for a local demonstration. Public hosting still needs an HTTPS reverse proxy with the same route restrictions, SPA history fallback, access and rate controls, and verification with representative Live traffic. Recheck keyboard and assistive technology behavior across browsers before release. The current browser implementation uses modern AbortSignal APIs. Evidence is a bounded snapshot. Neither availability, eligibility nor payment is guaranteed.
