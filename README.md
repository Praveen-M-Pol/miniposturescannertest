# Mini Gauntlet

A small cloud posture scanner. It reads a snapshot of AWS, Azure and Google Cloud configuration (`data/inventory.json`), runs ten security checks against every resource, stores the scans and findings in SQLite and shows them in a React dashboard.

| Part | Stack | Where |
|---|---|---|
| Scanner engine | Python 3.12, a check registry, `ThreadPoolExecutor` | [backend/app/scanner/](backend/app/scanner/) |
| REST API | FastAPI, Pydantic v2, SQLAlchemy 2, SQLite | [backend/app/](backend/app/) |
| Dashboard | React 18, TypeScript, Vite 8, TanStack Query, React Router 7 | [frontend/src/](frontend/src/) |
| Tests | pytest (136 tests), Vitest + React Testing Library (14 tests) | `backend/tests`, `frontend/src/**/*.test.tsx` |
| Packaging | One hardened Dockerfile per service, docker compose, named volumes | [docker-compose.yml](docker-compose.yml) |
| CI | GitHub Actions: lint, type-check, tests, dependency audits, image build, Trivy scan, SBOM and compose smoke test | [.github/workflows/ci.yml](.github/workflows/ci.yml) |
| Security | API key, rate limits, request limits, hardened containers | [§ 9 Security](#9-security) |
| Production design | AWS (ECS Fargate, RDS, OIDC) | [DEPLOY.md](DEPLOY.md) |

More detail: [backend/README.md](backend/README.md) · [frontend/README.md](frontend/README.md)

**CI:** [![CI](https://github.com/Praveen-M-Pol/miniposturescannertest/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Praveen-M-Pol/miniposturescannertest/actions/workflows/ci.yml?query=branch%3Amain): the badge shows the status of the latest commit on `main`; the link opens its runs, with the final commit's run at the top.

---

## 1. Running the application

**Prerequisites:**

| To run | You need |
|---|---|
| With Docker (option A) | Docker Desktop, or Docker Engine with Compose v2+ |
| Without Docker (option B) | Python 3.10+ and Node.js 20+ (22 recommended) |

### Option A: Docker (recommended, one command)

Run from the repository root.

**macOS / Linux:**

```bash
docker compose up --build
```

**Windows (PowerShell):**

```powershell
$env:BUILDX_BAKE_ENTITLEMENTS_FS=0   # works around a Compose v5 + Windows path quirk; harmless elsewhere
docker compose up --build
```

On Windows, the variable is needed only if the build stops with `additional privileges requested: pass "--allow=fs.read=..."`. That error comes from Compose's Bake builder and Windows paths, not from this project.

**Then open:**

| Service | URL |
|---|---|
| Dashboard | http://localhost:3000 |
| API | http://localhost:8000 |
| API docs (Swagger) | http://localhost:8000/docs |

No other steps are needed. Click **Run scan**. A full scan takes about 3 seconds and should give an overall score of **60.0**.

Both ports are bound to **127.0.0.1**, so they're reachable only from this machine. The API key that protects `POST /api/scans` is generated on first start, and the dashboard's nginx proxy adds it for you. To use the API directly, see [Using the API from the command line](#using-the-api-from-the-command-line).

**Day-to-day commands:**

| Task | Command |
|---|---|
| Start in the background | `docker compose up --build -d` |
| Show status and health | `docker compose ps` |
| Follow the logs | `docker compose logs -f` (or `docker compose logs -f api`) |
| Restart the API only | `docker compose restart api` |
| Rebuild after code changes | `docker compose up --build -d` |
| Stop (keep saved scans) | `docker compose down` |
| Stop and delete all saved scans | `docker compose down -v` |

Scans are stored in the `gauntlet-data` volume, so they survive `docker compose down` and restarts.

### Option B: Run the backend and frontend separately (development)

Stop the Docker stack first (`docker compose down`) so ports 8000 and 3000 are free. Use two terminals.

#### Terminal 1: backend API (port 8000)

**macOS / Linux:**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```

**Windows (PowerShell):**

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1      # if blocked, run once: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```

- The API reads `../data/inventory.json` by default and stores scans in `backend/gauntlet.db`.
- On first start it generates an API key in `backend/.api_key`, which is git-ignored.
- `--reload` restarts the server when code changes.
- Check it's up with `curl http://localhost:8000/api/health`, which returns `{"status":"ok"}`.

#### Terminal 2: frontend dashboard (port 5173)

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173. The Vite dev server proxies `/api` to `http://localhost:8000` and adds the API key from `backend/.api_key` (or `$GAUNTLET_API_KEY`), so no configuration is needed. Edits appear instantly.

To serve a production build locally instead, run `npm run build` and then `npm run preview`.

#### Optional backend settings

Set these before starting the API.

| Variable | Default | Meaning |
|---|---|---|
| `INVENTORY_PATH` | `../data/inventory.json` | Snapshot to scan |
| `DATABASE_URL` | `sqlite:///./gauntlet.db` | Any SQLAlchemy URL |
| `MAX_WORKERS` | `4` | Accounts scanned in parallel within one scan |
| `MAX_CONCURRENT_SCANS` | `2` | Scans allowed at once; more get `429` |
| `MAX_SCANS_RETAINED` | `500` | Older finished scans and their findings are deleted |
| `API_KEY` | _(empty)_ | Fixed key (≥ 24 chars). If empty, the key is read from or generated into `API_KEY_FILE` |
| `API_KEY_FILE` | `backend/.api_key` | Where the generated key is kept (Docker: `/secrets/api_key`) |
| `MAX_BODY_BYTES` | `16384` | Largest accepted request body; larger gets `413` |
| `ENABLE_DOCS` | `true` | Serve `/docs` and `/openapi.json`; set `false` in production |
| `CORS_ORIGINS` | `http://localhost:3000,http://localhost:5173` | Comma-separated origins |

With Docker, set `GAUNTLET_API_KEY` before `docker compose up` to use your own key instead of a generated one.

For example, `export MAX_WORKERS=2` on macOS/Linux, or `$env:MAX_WORKERS = "2"` in PowerShell.

### Using the API from the command line

Starting a scan needs the API key in an `X-API-Key` header. Reading results does not.

```bash
# Get the key: Docker / local run
KEY=$(docker compose exec -T api cat /secrets/api_key)
KEY=$(cat backend/.api_key)

curl -X POST http://localhost:8000/api/scans -H "X-API-Key: $KEY"              # scan all accounts -> 202
curl -X POST http://localhost:8000/api/scans -H "X-API-Key: $KEY" \
     -H "Content-Type: application/json" -d '{"account_ids": ["example-corp-gcp"]}'   # one account
curl -X POST http://localhost:3000/api/scans                                   # via the dashboard proxy (adds the key)
curl http://localhost:8000/api/scans                                           # list scans, newest first
curl http://localhost:8000/api/scans/<scan-id>                                 # counts and scores
curl "http://localhost:8000/api/scans/<scan-id>/findings?status=fail&severity=critical&page=1&page_size=25"
curl http://localhost:8000/api/checks                                          # the check catalog
```

On Windows PowerShell, use `curl.exe` instead of `curl`, or `Invoke-RestMethod`. Get the key with `$KEY = docker compose exec -T api cat /secrets/api_key`.

| Response | Meaning |
|---|---|
| `401` | Missing or wrong `X-API-Key` |
| `429` | Two scans are already running (`Retry-After: 5`), or more than 10 starts per minute through the dashboard |
| `413` | The request body is larger than 16 KB |

## 2. Running the tests and checks

### Backend

Run these from `backend/`, with the virtualenv activated.

```bash
pytest                    # 136 tests (about 10 s, including a real 3 s concurrency test)
pip-audit -r requirements.txt --strict   # known-vulnerability check, as in CI
pytest -v tests/test_golden.py   # just the expected results for data/inventory.json
ruff check .              # lint
ruff format --check .     # formatting
mypy app                  # type-check
```

### Frontend

Run these from `frontend/`.

```bash
npm test                  # Vitest + React Testing Library (14 tests)
npm audit --omit=dev      # shipped dependencies: expect 0 vulnerabilities
npm run test:watch        # watch mode
npm run lint              # ESLint, zero warnings allowed
npm run typecheck         # tsc --noEmit
npm run build             # type-check + production build
```

### Backend tests without installing Python

Run the suite in a throwaway container, from the repository root.

**macOS / Linux:**

```bash
docker run --rm -v "$PWD":/repo -w /repo/backend python:3.12.16-slim-trixie \
  sh -c "pip install -q -r requirements-dev.txt && ruff check . && pytest"
```

**Windows (PowerShell):**

```powershell
docker run --rm -v "${PWD}:/repo" -w /repo/backend python:3.12.16-slim-trixie sh -c "pip install -q -r requirements-dev.txt && ruff check . && pytest"
```

### Troubleshooting

| Problem | Fix |
|---|---|
| `port is already allocated` (3000 or 8000) | Another copy is running. Run `docker compose down`, or stop the local `uvicorn` / `npm run dev`. |
| Dashboard says **API unavailable** | The backend isn't running or isn't healthy. Check `docker compose ps` and `docker compose logs api`. |
| Windows `additional privileges requested … fs.read` | Set `$env:BUILDX_BAKE_ENTITLEMENTS_FS=0` and re-run. |
| Image pull fails with TLS or registry errors | A transient network problem. Re-run the command, or `docker pull` the base image first. |
| Old scans you want gone | Run `docker compose down -v`, or delete `backend/gauntlet.db` when running locally. |
| **Run scan** shows "missing or invalid API key" in local dev | Start the backend before the first scan, so it creates `backend/.api_key`; the Vite proxy reads it on each request. |
| `Vitest failed to find the current suite` on Windows | The terminal's drive letter is lower case (`d:\`). Run from `D:\…` (e.g. `cd D:\CODE\...` in PowerShell). This is a known Vitest-on-Windows path-casing issue; CI on Linux is unaffected. |
| `localhost` calls take about 200 ms on Windows | The ports are bound to IPv4 `127.0.0.1`, and `localhost` tries IPv6 `::1` first. Use `http://127.0.0.1:…` to skip the fallback. |
| You need the API from another machine | Deliberately not possible by default. Change `127.0.0.1:` in `docker-compose.yml` only behind a TLS proxy with real authentication. |

## 3. Architecture

```
            browser
               │  http://localhost:3000
┌──────────────▼───────────────┐        ┌───────────────────────────────────────────────┐
│ web  (nginx-unprivileged)    │ /api/* │ api  (uvicorn + FastAPI)                      │
│  • static React build        ├───────►│                                               │
│  • SPA fallback, CSP headers │        │  api.py ──► service.py ──► scanner/engine.py │
└──────────────────────────────┘        │   routes     ScanService     Scanner          │
                                        │                │  ▲          │  ThreadPool  │
                                        │      writes/   │  │ findings │  (4 workers) │
                                        │      reads     ▼  │          ▼              │
                                        │          SQLite (/data)  registry ─► checks/ │
                                        │          volume:          aws.py azure.py    │
                                        │          gauntlet-data    gcp.py             │
                                        └──────────────────────┬────────────────────────┘
                                                               │ reads (read-only mount)
                                                        data/inventory.json
```

### What happens during a scan

1. `POST /api/scans` runs these checks in order:
   1. The `X-API-Key` header must be valid, otherwise **401**.
   2. The body must be at most 16 KB, otherwise **413**.
   3. `account_ids` must be omitted, or be a list of 1–100 known IDs of at most 256 characters each. Otherwise **422**.
   4. Fewer than `MAX_CONCURRENT_SCANS` scans may be running, otherwise **429**.

   Then it inserts a scan row with status `RUNNING` and returns **202** right away.
2. The scan runs on the service's **own small thread pool**, never on the web server's request threads, so running scans can't slow other requests. `ScanService.run_scan`:
   1. loads the snapshot (`scanner/inventory.py`). The parsed result is cached until the file changes. If the file is missing or invalid, the scan becomes `FAILED` with a generic message, and the detailed reason goes only to the server log;
   2. runs `Scanner.scan`, one thread-pool task per account (`MAX_WORKERS`, default 4). Each task sleeps `simulated_latency_ms`, then runs every registered check for that account's provider;
   3. computes the summary (`scoring.py`), bulk-inserts the findings and marks the scan `COMPLETED`;
   4. deletes the oldest finished scans beyond `MAX_SCANS_RETAINED`.
3. The dashboard polls `GET /api/scans` (or `/api/scans/{id}`) every 1.5 s while a scan is `RUNNING`, then loads the findings.
4. On startup, any scan still `RUNNING` is marked `FAILED` ("interrupted by restart"), because an in-process job doesn't survive a restart.

### The CANNOT_SCAN rules (in `scanner/engine.py`)

| Situation | Result |
|---|---|
| Collection named in the account's `errors` | One CANNOT_SCAN finding per check on that collection. `resource_id = null`, and `details` names the error code, e.g. `Could not read iam_users: AccessDenied`. |
| Collection in neither `resources` nor `errors` | No findings. |
| A record whose fields can't be evaluated (e.g. `from_port: "twenty-two"`) | CANNOT_SCAN for that record, with the reason in `details` and a logged warning. The scan carries on. |
| A check that raises an unexpected exception | CANNOT_SCAN ("Check failed unexpectedly…"), with the traceback logged. The scan carries on. |
| A collection that isn't a list, or a record without its ID field | CANNOT_SCAN with an explanation. |

Age-based rules (AWS-IAM-02) use `snapshot_taken_at`, never the wall clock, so the same file always gives the same findings.

## 4. Code tour

### Backend: [backend/app/](backend/app/)

| File | Responsibility |
|---|---|
| [main.py](backend/app/main.py) | `create_app(settings)` factory: resolves the API key, builds the DB and service, runs the lifespan (create tables, recover interrupted scans, shut down the scan pool) and installs middleware (security headers, body-size limit, CORS). Can turn off `/docs`. `app = create_app()` is what uvicorn serves. |
| [config.py](backend/app/config.py) | `Settings.from_env()`: every environment variable in the table above. |
| [security.py](backend/app/security.py) | `resolve_api_key()` (env var, file, or generate a 256-bit key), `require_api_key` (constant-time compare, 401), `BodySizeLimitMiddleware` (413, including chunked bodies) and `SecurityHeadersMiddleware`. |
| [api.py](backend/app/api.py) | Thin HTTP routes. Validation is in the schemas and logic is in the service. `POST /api/scans` depends on `require_api_key` and maps the service's errors to 422 and 429. |
| [schemas.py](backend/app/schemas.py) | The Pydantic API contract (`ScanCreate` caps `account_ids` at 100 items of ≤ 256 chars, `ScanSummary`, `ScanDetail`, `FindingOut`, `FindingsPage`, `CheckOut`). Datetimes are serialised as UTC with a `Z` suffix. |
| [service.py](backend/app/service.py) | `ScanService`: concurrency-capped `start_scan` on a dedicated executor, `run_scan`, the snapshot cache, generic client-facing error messages, retention pruning, and the filtered, ordered, paginated findings query. |
| [models.py](backend/app/models.py) | SQLAlchemy models `Scan` and `Finding`. Findings store integer `status_rank` and `severity_rank` so the required order is a plain `ORDER BY` with an index. |
| [db.py](backend/app/db.py) | Engine and session factory. SQLite runs in WAL mode, so reads don't block the background writer. |
| [scoring.py](backend/app/scoring.py) | `posture_score()` (rounded half-up to 1 decimal, `None` when PASS + FAIL = 0) and `summarize()` (overall and per account). |
| [scanner/registry.py](backend/app/scanner/registry.py) | `Status`, `Severity`, `Check`, `CheckRegistry`, the `@register` decorator, `MalformedResource`, `CheckResult`, `ScanContext`. |
| [scanner/engine.py](backend/app/scanner/engine.py) | `Scanner`: concurrency, latency, the CANNOT_SCAN rules and isolation of failures per record. |
| [scanner/inventory.py](backend/app/scanner/inventory.py) | Loads and validates the snapshot, skips broken account records with a warning, and caps the file size. |
| [scanner/helpers.py](backend/app/scanner/helpers.py) | Defensive type helpers (`require_bool`, `require_list`, …), `clean()` for untrusted strings, timestamp parsing, and `evaluate_items()` for resources that hold several rules. |
| [scanner/netutils.py](backend/app/scanner/netutils.py) | Ports, port ranges, protocols, CIDRs and Azure source tags for the three SSH/RDP checks. |
| [scanner/checks/](backend/app/scanner/checks/) | `aws.py`, `azure.py` and `gcp.py` hold the ten checks. `__init__.py` imports every module in the package automatically. |

#### Adding a check

Write one function and decorate it. Nothing else needs to change: the engine, the API (`GET /api/checks`) and the dashboard all pick it up from the registry.

```python
# backend/app/scanner/checks/aws.py   (or a new file in checks/: it is auto-imported)
@register(id="AWS-EBS-01", title="EBS volume is encrypted", severity=Severity.MEDIUM,
          provider="aws", collection="ebs_volumes", resource_id_field="volume_id")
def ebs_encrypted(volume: dict[str, Any], _: ScanContext) -> CheckResult:
    if not require_bool(volume, "encrypted"):          # raises MalformedResource -> CANNOT_SCAN
        return failed("Volume is not encrypted at rest")
    return passed("Volume is encrypted")
```

### Frontend: [frontend/src/](frontend/src/)

| File | Responsibility |
|---|---|
| [api/client.ts](frontend/src/api/client.ts) | Typed `fetch` wrapper. `ApiError` carries the HTTP status. A network failure or a 502/503/504 gives a clear "API unreachable" message, and 401, 413 and 429 get readable messages. The browser never holds the API key. |
| [api/types.ts](frontend/src/api/types.ts) | TypeScript types that mirror `schemas.py`. |
| [api/hooks.ts](frontend/src/api/hooks.ts) | TanStack Query hooks. They poll every 1.5 s only while a scan is `RUNNING`; findings are fetched once the scan completes; a new scan appears in the list immediately. |
| [pages/ScansPage.tsx](frontend/src/pages/ScansPage.tsx) | Scan list: status, start time in the viewer's time zone, live duration, counts, score, and the **Run scan** button. |
| [pages/ScanDetailPage.tsx](frontend/src/pages/ScanDetailPage.tsx) | Score, counts by status, FAILs by severity, score per account, and the findings table with filters and pagination. Filters and page are kept in the URL. |
| [components/](frontend/src/components/) | `FindingsTable`, `FindingsFilters`, `Pagination`, `SummaryCards`, `Badges` and `States` (loading, empty and error). |
| [utils/format.ts](frontend/src/utils/format.ts) | Score (`N/A`), date (`Intl.DateTimeFormat` in the viewer's zone) and duration formatting. |

## 5. API reference

| Endpoint | Behaviour |
|---|---|
| `GET /api/health` | `200 {"status": "ok"}` |
| `GET /api/checks` | The catalog of ten checks: id, title, severity, provider, collection, resource_id_field. |
| `POST /api/scans` | **Requires `X-API-Key`.** Optional body `{"account_ids": [...]}`; omit it (or send `{}`) to scan every account. Returns `202` with the scan in `RUNNING` state. An empty list, an unknown ID, a wrong type, or more than 100 IDs gives `422`. A missing or wrong key gives `401`. Too many running scans gives `429` with `Retry-After`. A body over 16 KB gives `413`. |
| `GET /api/scans` | Every scan, newest first: `id, status, started_at, finished_at, account_ids, score, counts_by_status, error`. |
| `GET /api/scans/{id}` | The fields above plus `fail_counts_by_severity` and `accounts[]` (score and counts per account). Unknown ID gives `404`. |
| `GET /api/scans/{id}/findings` | Case-insensitive filters: `status, severity, provider, account_id, check_id`. Paging with `page` (≥1, default 1) and `page_size` (1–100, default 25). Returns `{items, total, page, page_size}`. Ordered FAIL → CANNOT_SCAN → PASS, then severity CRITICAL → LOW, then check ID, then resource ID. Unknown scan gives `404`; bad paging values give `422`. |

## 6. Expected results for the provided snapshot

The [golden test](backend/tests/test_golden.py) pins every one of the 49 findings. Summary:

| Account | PASS | FAIL | CANNOT_SCAN | Score |
|---|---|---|---|---|
| 123456789012 (aws, prod) | 14 | 10 | 0 | 58.3 |
| 210987654321 (aws, dev) | 2 | 1 | 4 | 66.7 |
| 8f14e45f-… (azure) | 4 | 3 | 0 | 57.1 |
| example-corp-gcp | 7 | 4 | 0 | 63.6 |
| **Overall** | **27** | **18** | **4** | **60.0** |

FAILs by severity: CRITICAL 7, HIGH 8, MEDIUM 2, LOW 1.

## 7. Assumptions

Each of these is an ambiguity I resolved myself; tests pin every one.

1. **`public_access_block: null`** means no Block Public Access configuration exists, so it is a **FAIL** (the bucket isn't protected), not CANNOT_SCAN. A missing flag counts as off. A non-boolean flag is CANNOT_SCAN.
2. **AWS-IAM-01 for users without console access** is a **PASS**: the rule doesn't apply, and the brief says anything that isn't FAIL or CANNOT_SCAN is a PASS.
3. **"Older than 90 days" is strict.** Age is `snapshot_taken_at − created_at` as an exact duration. Exactly 90 days (ci-deployer) passes; 90 days and 1 second fails. Inactive keys are ignored, whatever their age.
4. **What counts as "the internet":** `0.0.0.0/0` and `::/0` (any `/0`). For Azure, also the source tags `*`, `Internet` and `Any`. Other Azure service tags (e.g. `VirtualNetwork`) are not the internet.
5. **Admin ports** are 22 (SSH) and 3389 (RDP). A rule fails if its port range *contains* either one (e.g. 3000–3500, 3380–3400).
6. **Protocols:** tcp, udp and "all" (`-1`, `*`, `all`, `any`) can expose those ports; udp is included because RDP also uses UDP 3389. Protocol numbers 6 and 17 are understood. Other protocols (icmp, …) are ignored. "All" or a missing GCP `ports` list means every port.
7. **Azure NSG:** only rules that are both `Inbound` and `Allow` are evaluated. The data has no priorities, so a Deny rule never cancels an Allow rule; each Allow rule is judged on its own. Deny and Outbound rules never FAIL.
8. **GCP firewall:** disabled rules and `EGRESS` rules PASS. A missing direction is treated as `INGRESS`, GCP's default.
9. **A resource with several rules** where at least one rule is a confirmed exposure and another is unreadable is a **FAIL**; the details also mention the unreadable rule. It is CANNOT_SCAN only when nothing failed and something couldn't be read. A confirmed exposure is more useful than "couldn't scan".
10. **Region** is `null` for collection-level CANNOT_SCAN findings, which also have no resource.
11. **Unreadable snapshot at POST time:** the API still returns 202, and the scan then becomes `FAILED` with a generic message (the specific cause is in the server log). That is how "the whole scan crashes" shows up. Unknown-account validation is skipped in that case, because there is nothing to validate against.
12. **Broken account records** (no `account_id` or `provider`) are skipped with a warning. Duplicate account IDs keep the first record.
13. **Rounding** is half-up to one decimal (`Decimal`), which avoids float banker's rounding surprises.
14. **Timestamps** are stored as naive UTC and returned with a `Z`. The dashboard converts them to the viewer's time zone.

## 8. Decisions and trade-offs

- **Threads, not asyncio, for the scanner.** Checks are plain synchronous functions, which keeps writing a check trivial. The latency stands in for I/O-bound SDK calls (boto3 is synchronous), and a thread pool with `max_workers` is exactly the "configurable worker limit" asked for. `pool.map` keeps results in inventory order, so output is deterministic.
- **An in-process scan pool instead of a job queue.** Scans run on a dedicated `ThreadPoolExecutor` of size `MAX_CONCURRENT_SCANS`, separate from the web server's request threads. I first used FastAPI `BackgroundTasks`, but they share Starlette's 40-thread pool with every request, and a burst of scans froze the whole API (see [§ 9](#9-security)). The cost is that a scan in progress is lost on restart; such scans are marked FAILED at startup. In production I'd use a queue (SQS) and a worker. See DEPLOY.md.
- **Summary cached on the scan row.** Counts and scores are computed once when the scan completes and stored as JSON, so `GET /api/scans` doesn't aggregate every scan's findings on each poll. Findings are immutable after completion, so the cache can't go stale.
- **Ordering in SQL.** Integer rank columns plus an index make the required ordering and pagination a single indexed query, rather than sorting in Python.
- **SQLite + WAL.** No extra container, and the file lives in a volume. Because SQLAlchemy is used throughout, `DATABASE_URL=postgresql+psycopg://…` would work after adding a driver.
- **Untrusted input.** Every string from the snapshot is type-checked, stripped of control characters and length-capped (`helpers.clean`) before storage. The UI renders it only as React text: ESLint bans `dangerouslySetInnerHTML` and `innerHTML`, and a test checks that the `<img onerror>` payload shows up as literal text. nginx sends a strict CSP as defence in depth. FAIL details never include free-text fields such as `description`.
- **Same-origin API.** nginx proxies `/api` to the API container (and Vite does the same in dev), so the browser needs no CORS. CORS is still configurable for direct access.
- **Inventory mounted, not baked in.** The snapshot is input data, so compose mounts `./data` read-only. The image stays generic.
- **No component library.** About 150 lines of CSS cover a 1280-pixel desktop layout without pulling in a dependency.
- **Build-stage base image.** The frontend build stage uses `node:22-trixie-slim` rather than Alpine, because Rollup's native parser overflows musl's small thread stack. Only the nginx runtime image ships.

## 9. Security

The snapshot comes from a customer's cloud, so every string in it is untrusted. The API also shouldn't be something anyone can overload. A security review of the first version found the issues below; all are fixed, and each fix has a test or a CI check.

### Findings and fixes

| # | Severity | Finding | Fix | Verified by |
|---|---|---|---|---|
| 1 | High | **Unauthenticated DoS.** Anyone could call `POST /api/scans`, with no limit. Scans shared Starlette's 40-thread pool with all requests, so 120 rapid POSTs pushed `/api/health` from 6 ms to about 3 s, and the database grew without bound. | API key on `POST /api/scans`; at most `MAX_CONCURRENT_SCANS` (2) running, otherwise `429` + `Retry-After`; scans on a dedicated executor; nginx rate limit (10 starts/min per IP, GET polling exempt); retention of `MAX_SCANS_RETAINED` scans; snapshot parsed once and cached. | `tests/test_security.py`. On the live stack, the same 120-POST flood left health flat (116 requests rejected with 429). |
| 2 | High | **Vulnerable dependencies.** `starlette 0.41.3` had 14 advisories; `react-router-dom 6.28` had a high one; dev tooling (vitest/tinypool, vite, esbuild) had criticals. | FastAPI 0.164 / Starlette 1.10 / uvicorn 0.54; React Router 7.18; Vite 8, Vitest 5, typescript-eslint 8.73. | `pip-audit --strict` and `npm audit --omit=dev` both report 0, enforced in CI. |
| 3 | High | **Outdated base images.** 92 fixable HIGH/CRITICAL OS CVEs across the two images (OpenSSL, GnuTLS, libxml2, xz, …). | Current patch tags (`python:3.12.16-slim-trixie`, `nginx-unprivileged:1.30.6-alpine3.24`) plus `apt-get upgrade` / `apk upgrade` at build time; removed unused `curl` and `pip`. | Trivy: 0 fixable HIGH/CRITICAL in both images, enforced in CI. |
| 4 | Medium | **API exposed to the network.** Port 8000 was published on `0.0.0.0`, which bypassed nginx's limits and headers. There was no body-size limit, and `account_ids` was unbounded. | Both ports bound to `127.0.0.1`; 16 KB body limit in the API (Content-Length *and* streamed bodies) and in nginx; ≤ 100 account IDs of ≤ 256 chars; `/docs` can be turned off (`ENABLE_DOCS=false`). | `test_oversized_*`, `test_too_many_account_ids_is_422`, `test_docs_can_be_disabled` |
| 5 | Low | **Information disclosure.** The `error` field of a FAILED scan contained server file paths and parser errors. | Generic client messages; the details go to the server log only. | `test_unreadable_snapshot_marks_scan_failed` asserts that no path appears. |
| 6 | Low | **Unhandled exceptions at POST.** A deeply nested snapshot raised `RecursionError`, which caused a 500. | Any snapshot error at creation is caught, and the scan FAILs cleanly. | `test_deeply_nested_snapshot_fails_scan_instead_of_500` |
| 7 | Low | **Container hardening gaps.** | Read-only root filesystem, `cap_drop: [ALL]`, `no-new-privileges`, memory, CPU and PID limits, log rotation, tmpfs for scratch space. Both containers run non-root (uid 10001 and 101). | Checked on the live stack: `CapEff` = 0, writing to `/` fails. |
| 8 | Low | **Supply chain in CI.** Actions were pinned by tag. | Every action is pinned to a full commit SHA; the workflow token is read-only; `persist-credentials: false`; CycloneDX SBOMs are uploaded as an artifact. | `.github/workflows/ci.yml` |

### How the API key works

```
browser ──► nginx :3000 ──(adds X-API-Key on POST /api/scans)──► api :8000 (checks it)
                ▲ reads key (read-only)                                │ generates key on first start
                └──────────── volume gauntlet-secrets ◄─────────────────┘
```

- **Generation:** on first start the API generates a 256-bit key (`secrets.token_urlsafe(32)`) into the `gauntlet-secrets` volume. The dashboard's nginx mounts that volume read-only and adds the key when it proxies `POST /api/scans`. It overwrites any `X-API-Key` the client sent, so the browser never sees or holds the key.
- **Nothing to commit:** there is no key in the repository, the images, or the JavaScript bundle (verified with `grep` on the built bundle), and no setup step.
- **Fails closed:** if nginx can't read a valid key, it doesn't start.
- **Read endpoints** stay open, because they return only scan results.

**Trust model:** the dashboard is the front door, so anyone who can open http://localhost:3000 can start scans; the nginx rate limit and the concurrency cap bound that. Exposing it beyond localhost would need real user authentication in front (DEPLOY.md: ALB with OIDC/Cognito). The API key stops anything *else* on the host network from starting scans directly.

### What was already sound

- **XSS:** snapshot strings render only as React text. ESLint bans `dangerouslySetInnerHTML`, `innerHTML` and `outerHTML`; a test proves the `<img onerror>` payload shows as literal text; nginx sends a strict CSP with no inline scripts.
- **SQL injection:** every query is parameterised through SQLAlchemy, and filters and paging are bounded.
- **Untrusted values:** they're type-checked, stripped of control characters (which also blocks forged log lines) and length-capped. The snapshot file is capped at 50 MB, and the latency value at 60 s.
- **Secrets and CORS:** no secrets in the repository, and `.env` and `.api_key` are git-ignored. CORS allows only localhost origins.

### Accepted residual risk

- **Dev-only dependency advisory:** `picomatch` (GHSA-fc5q-39xc-vjpf, high, ReDoS) has no fixed release; the advisory covers every version up to 4.0.7, which is the latest. It is used only by build and test tools (Vite, Vitest, typescript-eslint), never in the shipped bundle, and is exploitable only with attacker-controlled glob patterns. CI fails on any critical advisory across all dependencies and on any moderate-or-worse advisory in shipped dependencies, so a fix release will be picked up when it appears.
- **Generated key file permissions:** the key file is `0644` inside a volume mounted only into this stack's two containers, because nginx runs as a different uid and must read it. In production, use a secrets manager (DEPLOY.md).

## 10. Unfinished, and what I'd do next

- **Stretch goals done:**
  - API key on the endpoint that starts scans (half of "Export and auth").
  - Supply-chain checks in CI: Trivy, a CycloneDX SBOM, pip-audit and npm audit.
- **Stretch goals not done:**
  - IaC
  - live AWS mode with moto
  - CIS mapping
  - scan comparison
  - CSV export
- **Next, in priority order:**
  1. Scan comparison (new, resolved and unchanged FAILs), which is cheap given the stored findings.
  2. Real user authentication in front of the dashboard (OIDC), with per-user audit logs of who started each scan.
  3. A durable job queue and a separate worker.
  4. Postgres plus Alembic migrations.
  5. Terraform for the DEPLOY.md design.
  6. Dependabot or Renovate to keep the pinned images and packages patched automatically.
- **Smaller items:**
  - Structured JSON logs with the scan ID on every line.
  - Cancelling a running scan.
  - Showing a finding's raw resource in a drawer.
  - Playwright end-to-end tests against the compose stack.

## 11. Time spent and AI usage

| Part | Approx. time |
|---|---|
| Reading the brief, working through the expected results by hand | 0.5 h |
| Scanner engine, registry, ten checks and their tests | 3 h |
| API, persistence and API tests | 2 h |
| Dashboard and component tests | 3 h |
| Docker, compose, nginx, CI | 1.5 h |
| Security review and fixes | 2 h |
| README, DEPLOY.md | 1 h |

**AI assistance:** I used Claude (Anthropic) as a coding assistant throughout:

- summarising the brief and planning the work;
- calculating the expected result for every resource in the snapshot;
- running a security review and implementing the fixes in [§ 9](#9-security).

I reviewed, ran and adjusted every file. Two examples: the `node:alpine` Rollup crash, and the Compose-on-Windows Bake workaround.
