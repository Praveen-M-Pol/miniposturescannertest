"""Loading and validating the inventory snapshot (inventory.json)."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from app.scanner.helpers import clean, parse_timestamp
from app.scanner.registry import MalformedResource

log = logging.getLogger(__name__)

# Refuse absurdly large snapshots rather than reading them into memory.
MAX_INVENTORY_BYTES = 50 * 1024 * 1024


class InventoryError(Exception):
    """The snapshot as a whole can't be used; the scan must FAIL."""


@dataclass(frozen=True)
class Inventory:
    snapshot_taken_at: datetime
    accounts: list[dict[str, Any]]

    @property
    def account_ids(self) -> list[str]:
        return [a["account_id"] for a in self.accounts]

    def select(self, account_ids: list[str] | None) -> list[dict[str, Any]]:
        if not account_ids:
            return list(self.accounts)
        wanted = set(account_ids)
        return [a for a in self.accounts if a["account_id"] in wanted]


def parse_inventory(data: Any) -> Inventory:
    if not isinstance(data, dict):
        raise InventoryError("inventory must be a JSON object")
    try:
        taken_at = parse_timestamp(data.get("snapshot_taken_at"), "snapshot_taken_at")
    except MalformedResource as exc:
        raise InventoryError(str(exc)) from exc

    raw_accounts = data.get("accounts")
    if not isinstance(raw_accounts, list):
        raise InventoryError("inventory.accounts must be a list")

    accounts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, account in enumerate(raw_accounts):
        # A broken account record is skipped with a warning; it must not stop the scan.
        if not isinstance(account, dict):
            log.warning("Skipping account #%d: not an object", index)
            continue
        account_id = account.get("account_id")
        provider = account.get("provider")
        if not isinstance(account_id, str) or not account_id.strip():
            log.warning("Skipping account #%d: missing account_id", index)
            continue
        if not isinstance(provider, str):
            log.warning("Skipping account %s: missing provider", clean(account_id))
            continue
        account_id = clean(account_id)
        if account_id in seen:
            log.warning("Skipping duplicate account %s", account_id)
            continue
        seen.add(account_id)
        accounts.append({**account, "account_id": account_id, "provider": provider.lower()})
    return Inventory(snapshot_taken_at=taken_at, accounts=accounts)


def load_inventory(path: str | Path) -> Inventory:
    file = Path(path)
    try:
        size = file.stat().st_size
        if size > MAX_INVENTORY_BYTES:
            raise InventoryError(f"inventory is too large ({size} bytes)")
        data = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise InventoryError(f"inventory file not found: {file}") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise InventoryError(f"inventory file can't be read: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise InventoryError(f"inventory is not valid JSON: {exc}") from exc
    return parse_inventory(data)
