from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.scanner.registry import CheckResult, ScanContext, registry

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_INVENTORY = REPO_ROOT / "data" / "inventory.json"
SNAPSHOT = datetime(2026, 10, 1, tzinfo=timezone.utc)
CTX = ScanContext(snapshot_taken_at=SNAPSHOT)
TEST_API_KEY = "test-key-0123456789-abcdefghij"  # not a secret: only used by the test suite


def run_check(check_id: str, resource: dict[str, Any], context: ScanContext = CTX) -> CheckResult:
    check = registry.get(check_id)
    assert check is not None, f"{check_id} is not registered"
    return check.evaluate(resource, context)


def write_inventory(path: Path, data: dict[str, Any]) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def fast_copy_of_real_inventory(tmp_path: Path) -> Path:
    """The real snapshot with latencies zeroed so API tests run instantly."""
    data = json.loads(REAL_INVENTORY.read_text(encoding="utf-8"))
    for account in data["accounts"]:
        account["simulated_latency_ms"] = 0
    return write_inventory(tmp_path / "inventory.json", data)
