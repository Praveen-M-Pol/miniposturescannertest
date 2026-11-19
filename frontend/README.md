# Mini Gauntlet: dashboard

React 18 + TypeScript single-page app for the Mini Gauntlet API. For the project overview see the [root README](../README.md).

## Stack

- **Vite 8** for the dev server and build. **Vitest 5** with **React Testing Library** and jsdom 29 for tests. Requires Node ≥ 22.13.
- **TanStack Query 5** for fetching, caching, polling, and loading and error state.
- **React Router 7** (via `react-router-dom`) with two routes: `/` (scans) and `/scans/:scanId` (one scan).
- Plain CSS ([src/styles.css](src/styles.css)), no component library, aimed at a 1280-pixel desktop layout.
- **ESLint 9** (typescript-eslint, react-hooks, `react/no-danger`) and `tsc --noEmit` with `strict` and `noUncheckedIndexedAccess`.

## Layout

```
src/
├── main.tsx                 QueryClient + BrowserRouter + <App/>
├── App.tsx                  top bar and routes (+ 404 page)
├── api/
│   ├── types.ts             types mirroring backend/app/schemas.py
│   ├── client.ts            fetch wrapper, ApiError (status=null when unreachable)
│   └── hooks.ts             useScans, useScan, useFindings, useStartScan (polling rules)
├── pages/
│   ├── ScansPage.tsx        list of scans + "Run scan"
│   └── ScanDetailPage.tsx   score, counts, per-account table, filtered paginated findings
├── components/
│   ├── FindingsTable.tsx    findings rows (text only, never HTML)
│   ├── FindingsFilters.tsx  status / severity / provider / account selects
│   ├── Pagination.tsx       "1–25 of 49 · page 1 of 2", Previous / Next
│   ├── SummaryCards.tsx     counts by status, FAILs by severity, score per account
│   ├── Badges.tsx           StatusBadge, SeverityBadge, ScoreBadge ("N/A" for null)
│   └── States.tsx           Loading, EmptyState, ErrorState (with Retry)
├── hooks/useNow.ts          ticking clock for live durations of running scans
├── utils/format.ts          score, date (viewer's time zone), duration formatting
└── test/                    setup.ts and render helpers / fixtures
```

## Behaviour

- **Polling:** the scans list re-fetches every 1.5 s while any scan is `RUNNING`, and the scan page does the same while its scan is running. Polling stops once nothing is running. A newly started scan is added to the list straight from the POST response.
- **Findings:** they are only requested once the scan is `COMPLETED`, because the backend writes them at the end. Order and paging come from the API unchanged.
- **Filters and page live in the URL** (`?status=FAIL&provider=gcp&page=2`), so a view can be reloaded or shared. Changing a filter resets to page 1.
- **Times** are rendered with `Intl.DateTimeFormat` in the viewer's time zone. Durations update live while a scan is running.
- **States:**
  - a loading spinner;
  - empty states ("No scans yet", "No findings match these filters", "Scan not found");
  - error states with Retry. When the API can't be reached (a network error, or nginx returning 502/503/504), the error says *API unavailable*.
- **Untrusted text:** every snapshot string is rendered as a React text node, which React escapes. ESLint fails the build on `dangerouslySetInnerHTML`, `innerHTML` and `outerHTML`. nginx also sends a strict `Content-Security-Policy` with no inline script.

## Scripts

```bash
npm ci
npm run dev         # http://localhost:5173 ; /api is proxied to http://localhost:8000
npm test            # vitest run (14 tests); on Windows run from an upper-case drive path (D:\...)
npm run lint        # eslint, zero warnings allowed
npm run typecheck   # tsc --noEmit
npm run build       # type-check + production build into dist/
```

Set `VITE_API_BASE_URL` at build time to call an API on a different origin. By default it is empty, meaning same-origin `/api`.

## Tests

| File | Covers |
|---|---|
| `components/FindingsTable.test.tsx` | Rows, status and severity badges, account-level CANNOT_SCAN rows; **the XSS payload is shown as literal text and no `<img>` element is created** |
| `components/Badges.test.tsx` | `N/A` for a null score, one-decimal formatting, status labels |
| `pages/ScansPage.test.tsx` | API-down error state with Retry, empty state, list rendering (score, duration, N/A), a rate-limited start (nginx's HTML 429) shows a readable message, Run scan issues a POST and shows the scan as Running |
| `pages/ScanDetailPage.test.tsx` | Score, counts and per-account score; a filter change calls the API with `status=FAIL&page=1`; 404 shows "Scan not found"; a running scan shows progress and doesn't fetch findings |

## Docker

- **Build stage:** `node:22.23.5-trixie-slim` runs `npm ci && npm run build`.
- **Runtime:** `nginxinc/nginx-unprivileged:1.30.6-alpine3.24` with nginx upgraded in place to nginx.org's 1.30.7 package for HIGH CVE fixes (temporary until a 1.30.7 image is published; see the Dockerfile) (uid 101) serves `dist/` on port 3000 and proxies `/api/` to `api:8000`.
  - The image applies Alpine security updates at build time and removes `curl`.
  - It serves `/healthz` for the `HEALTHCHECK`. The image is about 90 MB.
- **Config:** [docker/default.conf.template](docker/default.conf.template) is rendered at start by the image's `envsubst` step. Only `${API_KEY}` is substituted (`NGINX_ENVSUBST_FILTER`). It sets:
  - **Rate limits:** `POST /api/scans` is limited to 10 per minute per IP (burst 5, then `429`); GET polling is not limited.
  - **Size limit:** request bodies are capped at 16 KB.
  - **Security headers:** CSP, `nosniff`, `X-Frame-Options`, `Referrer-Policy` and `Permissions-Policy`.
- **API key injection:** [docker/15-load-api-key.envsh](docker/15-load-api-key.envsh) loads the key from the shared read-only volume (`/run/gauntlet/api_key`, written by the API) or from `$API_KEY`. It validates the key's format and length and refuses to start without one.
  - nginx adds the key only when proxying `POST /api/scans`, overwriting anything the client sent.
  - The key is never in the JavaScript bundle and never reaches the browser.
- **Dev server:** the Vite proxy in [vite.config.ts](vite.config.ts) does the same using `backend/.api_key` or `$GAUNTLET_API_KEY`.
