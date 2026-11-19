# Mini Gauntlet: API and scanner engine

FastAPI service that runs posture scans over `data/inventory.json` and serves the results. For the project overview see the [root README](../README.md).

## Layout

```
backend/
├── app/
│   ├── main.py            create_app() factory, lifespan, middleware; `app` for uvicorn
│   ├── config.py          Settings.from_env()
│   ├── security.py        API key (resolve/generate, check), body-size + security-header middleware
│   ├── api.py             HTTP routes (thin)
│   ├── schemas.py         Pydantic request/response models = the API contract
│   ├── service.py         ScanService: scan lifecycle and queries
│   ├── models.py          SQLAlchemy ORM: Scan, Finding
│   ├── db.py              Engine/session factory; SQLite pragmas (WAL, FKs, busy timeout)
│   ├── scoring.py         posture_score(), summarize()
│   └── scanner/
│       ├── registry.py    Status/Severity enums, Check, CheckRegistry, @register, MalformedResource
│       ├── engine.py      Scanner: thread pool, latency, CANNOT_SCAN rules
│       ├── inventory.py   load/validate the snapshot
│       ├── helpers.py     defensive type helpers, clean(), parse_timestamp(), evaluate_items()
│       ├── netutils.py    ports, ranges, protocols, CIDRs, Azure source tags
│       └── checks/        aws.py · azure.py · gcp.py (auto-imported)
├── tests/
│   ├── helpers.py         run_check(), fixture inventories
│   ├── conftest.py        TestClient factory over a temp SQLite DB
│   ├── test_checks_*.py   PASS / FAIL / CANNOT_SCAN and edge cases for every check
│   ├── test_engine.py     registry, CANNOT_SCAN rules, inventory loading, concurrency timing
│   ├── test_golden.py     all 49 findings and every score for the real snapshot
│   └── test_api.py        endpoints, 202/404/422, filters, ordering, pagination, restart
├── Dockerfile             multi-stage, python:3.12.16-slim-trixie, uid 10001, HEALTHCHECK
├── requirements.txt       runtime pins
├── requirements-dev.txt   + pytest, httpx, ruff, mypy
└── pyproject.toml         ruff / pytest / mypy config
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `INVENTORY_PATH` | `../data/inventory.json` (relative to the repo) | Snapshot to scan. It is re-read on every scan, so editing the file needs no restart. |
| `DATABASE_URL` | `sqlite:///./gauntlet.db` | Any SQLAlchemy URL. Docker uses `sqlite:////data/gauntlet.db` in a volume. |
| `MAX_WORKERS` | `4` | Accounts scanned in parallel (must be ≥ 1). |
| `CORS_ORIGINS` | `http://localhost:3000,http://localhost:5173` | Comma-separated. Not needed behind the nginx proxy. |
| `MAX_CONCURRENT_SCANS` | `2` | Size of the dedicated scan pool. Further `POST /api/scans` calls get `429` + `Retry-After: 5`. |
| `MAX_SCANS_RETAINED` | `500` | After each scan, older finished scans and their findings are deleted. |
| `API_KEY` | _(empty)_ | Key required in `X-API-Key` to start scans (≥ 24 chars). If empty, `API_KEY_FILE` is used. |
| `API_KEY_FILE` | `backend/.api_key` | Read if present, otherwise a random 256-bit key is generated into it. Docker: `/secrets/api_key`. |
| `MAX_BODY_BYTES` | `16384` | Larger request bodies get `413`, whether sent with Content-Length or chunked. |
| `ENABLE_DOCS` | `true` | Serve `/docs` and `/openapi.json`. Turn off in production. |

## Run and test

```bash
pip install -r requirements-dev.txt
uvicorn app.main:app --reload          # http://localhost:8000/docs
pytest                                 # 136 tests, about 10 s (includes the real 3 s concurrency test)
ruff check . && ruff format --check . && mypy app
pip-audit -r requirements.txt --strict # known-vulnerability check (also in CI)
```

## How the engine works

```python
inventory = load_inventory(path)  # InventoryError -> scan FAILED
results = Scanner(registry, max_workers=4).scan(inventory, account_ids=None)
# -> list[AccountResult(account_id, name, provider, findings=[Finding, ...])]
```

For each account, running on a pool thread:

1. Sleep `simulated_latency_ms`. Invalid or negative values become 0 with a warning, and the wait is capped at 60 s.
2. For each check registered for the account's provider:
   - the collection is in `errors`: one CANNOT_SCAN finding with no resource, and the error code in `details`;
   - the collection is missing: no findings;
   - the collection isn't a list: one CANNOT_SCAN finding;
   - otherwise, each record is evaluated separately:
     - not an object, or missing its ID field: CANNOT_SCAN;
     - `check.evaluate()` raises `MalformedResource`: CANNOT_SCAN with the reason, and a warning is logged;
     - any other exception: CANNOT_SCAN, and the traceback is logged;
     - otherwise the check's PASS or FAIL result, with `details`.

A check is a pure function `(resource: dict, ctx: ScanContext) -> CheckResult`. It has no I/O and no clock. `ctx.snapshot_taken_at` is the only notion of "now".

### Multi-rule resources

Security groups, NSGs, firewall `allowed` entries, IAM bindings and access keys all go through `helpers.evaluate_items()`:

- Any confirmed problem makes the resource **FAIL**. The details list every problem and also mention unreadable sub-items.
- It is **CANNOT_SCAN** only if nothing failed and some sub-item was malformed.
- Otherwise it is **PASS**.

### Check catalog

| ID | Severity | Collection (ID) | FAIL when |
|---|---|---|---|
| AWS-S3-01 | HIGH | `s3_buckets` (`name`) | `public_access_block` is null, or any of its four flags is false or missing |
| AWS-EC2-01 | CRITICAL | `security_groups` (`group_id`) | An ingress rule with tcp, udp or all protocols has a port range containing 22 or 3389 and a `/0` CIDR |
| AWS-IAM-01 | HIGH | `iam_users` (`user_name`) | `console_access` is true and `mfa_enabled` is false |
| AWS-IAM-02 | MEDIUM | `iam_users` (`user_name`) | An **Active** key is more than 90 days older than `snapshot_taken_at` |
| AWS-RDS-01 | HIGH | `rds_instances` (`db_instance_id`) | `publicly_accessible` is true |
| AZ-STG-01 | HIGH | `storage_accounts` (`name`) | `allow_blob_public_access` is true |
| AZ-NSG-01 | CRITICAL | `network_security_groups` (`name`) | An **Inbound Allow** rule has a source of `*`, `Internet`, `Any` or a `/0`, and `destination_ports` contain 22 or 3389 |
| GCP-GCS-01 | HIGH | `gcs_buckets` (`name`) | Any binding grants a role to `allUsers` or `allAuthenticatedUsers` |
| GCP-GCS-02 | LOW | `gcs_buckets` (`name`) | `uniform_bucket_level_access` is false |
| GCP-VPC-01 | CRITICAL | `firewall_rules` (`name`) | An enabled INGRESS rule has a `/0` source range, and an allowed entry with tcp, udp or all protocols covers 22 or 3389 |

Example FAIL details:

- `Ingress rule #1 allows tcp on ports 3000-3500 from 0.0.0.0/0 (exposes RDP/3389)`
- `Rule 'allow-mgmt-range' (Inbound Allow) permits any protocol on ports 3380-3400 from 0.0.0.0/0 (exposes RDP/3389)`
- `Active access key example-key-0003 is 91 days old (created 2026-07-02, limit is 90 days)`

## Persistence

- **`scans`:**
  - `id` (UUID), `status`, `started_at`, `finished_at`, `account_ids` (JSON) and `error`
  - `summary` (JSON: overall and per-account counts and scores, written once on completion)
- **`findings`:**
  - the API fields
  - `status_rank` and `severity_rank`, used for the indexed `ORDER BY status_rank, severity_rank, check_id, resource_id`

Tables are created at startup (`create_all`). Scans left `RUNNING` by a restart are marked `FAILED`.

## Security notes

- The snapshot is untrusted. Every stored string goes through `helpers.clean()`, which converts to `str`, replaces control characters and caps the length. Types are validated before use. The file size is capped at 50 MB.
- No string from the snapshot is ever evaluated or used to build SQL. All queries are parameterised by SQLAlchemy.
- **Starting scans requires `X-API-Key`.** The key is compared in constant time (`hmac.compare_digest`); a missing or wrong key gives `401` with `WWW-Authenticate: ApiKey`. Read endpoints are open. Swagger shows an **Authorize** button for the key.
- **Bounded work:**
  - At most `MAX_CONCURRENT_SCANS` scans run at once, on a dedicated executor, so request threads are never used for scanning.
  - Request bodies are capped at 16 KB, and `account_ids` at 100 IDs of at most 256 characters.
  - Old scans are pruned.
  - The parsed snapshot is cached by path, mtime and size.
- **No internal details in responses:** a FAILED scan's `error` is a fixed generic message, while the cause (path, parser error, traceback) is logged. Every response carries `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` and `Cache-Control: no-store`, and uvicorn sends no `Server` header.
- **Container:**
  - runs as uid 10001 with a read-only root filesystem, all capabilities dropped and `no-new-privileges`;
  - Debian security updates are applied at build time, and `pip` is removed from the runtime image;
  - the image holds only the venv and `app/`, and the snapshot is mounted read-only.
- See the [root README, § 9](../README.md#9-security) for the full review and its verification.
