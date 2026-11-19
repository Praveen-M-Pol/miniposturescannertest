"""The scan engine: runs every registered check over every selected account.

Accounts are scanned concurrently on a thread pool (the work is I/O-shaped:
each account first waits ``simulated_latency_ms``, standing in for cloud API
calls). A failure inside one check or one record never stops the scan; it
becomes a CANNOT_SCAN finding and a logged warning.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import app.scanner.checks  # noqa: F401 - importing registers every check
from app.scanner.helpers import clean
from app.scanner.inventory import Inventory
from app.scanner.registry import (
    Check,
    CheckRegistry,
    MalformedResource,
    ScanContext,
    Status,
    registry,
)

log = logging.getLogger(__name__)

MAX_LATENCY_SECONDS = 60.0


@dataclass(frozen=True)
class Finding:
    check_id: str
    title: str
    provider: str
    account_id: str
    region: str | None
    resource_id: str | None
    status: Status
    severity: str
    details: str


@dataclass
class AccountResult:
    account_id: str
    name: str
    provider: str
    findings: list[Finding] = field(default_factory=list)


class Scanner:
    def __init__(
        self,
        check_registry: CheckRegistry = registry,
        max_workers: int = 4,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be >= 1")
        self.registry = check_registry
        self.max_workers = max_workers
        self._sleep = sleep

    def scan(
        self, inventory: Inventory, account_ids: list[str] | None = None
    ) -> list[AccountResult]:
        accounts = inventory.select(account_ids)
        context = ScanContext(snapshot_taken_at=inventory.snapshot_taken_at)
        if not accounts:
            return []
        with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="scan") as pool:
            # map() keeps the input order, so results are deterministic.
            return list(pool.map(lambda a: self.scan_account(a, context), accounts))

    # -- one account -------------------------------------------------------

    def scan_account(self, account: dict[str, Any], context: ScanContext) -> AccountResult:
        account_id = account["account_id"]
        provider = account["provider"]
        result = AccountResult(
            account_id=account_id,
            name=clean(account.get("name") or account_id),
            provider=provider,
        )
        self._sleep(self._latency_seconds(account))

        errors = account.get("errors") or {}
        if not isinstance(errors, dict):
            log.warning("Account %s: 'errors' is not an object; ignoring it", account_id)
            errors = {}
        resources = account.get("resources") or {}
        if not isinstance(resources, dict):
            log.warning("Account %s: 'resources' is not an object; ignoring it", account_id)
            resources = {}

        for check in self.registry.for_provider(provider):
            try:
                result.findings.extend(
                    self._run_check(check, account_id, errors, resources, context)
                )
            except Exception:  # pragma: no cover - defensive; _run_check already isolates records
                log.exception("Check %s crashed for account %s", check.id, account_id)
                result.findings.append(
                    self._finding(
                        check,
                        account_id,
                        None,
                        None,
                        Status.CANNOT_SCAN,
                        "Check failed unexpectedly for this account",
                    )
                )
        return result

    @staticmethod
    def _latency_seconds(account: dict[str, Any]) -> float:
        raw = account.get("simulated_latency_ms", 0)
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) or raw < 0:
            log.warning("Account %s: invalid simulated_latency_ms; using 0", account["account_id"])
            return 0.0
        return min(raw / 1000.0, MAX_LATENCY_SECONDS)

    # -- one check over one collection -------------------------------------

    def _run_check(
        self,
        check: Check,
        account_id: str,
        errors: dict[str, Any],
        resources: dict[str, Any],
        context: ScanContext,
    ) -> list[Finding]:
        # Rule 1: a collection named in `errors` couldn't be read at all.
        if check.collection in errors:
            code = clean(errors[check.collection], 120)
            return [
                self._finding(
                    check,
                    account_id,
                    None,
                    None,
                    Status.CANNOT_SCAN,
                    f"Could not read {check.collection}: {code}",
                )
            ]

        # Rule 2: a collection missing from both resources and errors has nothing to scan.
        items = resources.get(check.collection)
        if items is None:
            return []
        if not isinstance(items, list):
            log.warning("Account %s: %s is not a list", account_id, check.collection)
            return [
                self._finding(
                    check,
                    account_id,
                    None,
                    None,
                    Status.CANNOT_SCAN,
                    f"Collection {check.collection} is malformed (expected a list)",
                )
            ]

        return [
            self._evaluate(check, account_id, item, index, context)
            for index, item in enumerate(items)
        ]

    def _evaluate(
        self, check: Check, account_id: str, item: Any, index: int, context: ScanContext
    ) -> Finding:
        resource_id: str | None = None
        region: str | None = None
        if isinstance(item, dict):
            raw_id = item.get(check.resource_id_field)
            if isinstance(raw_id, (str, int)) and not isinstance(raw_id, bool) and str(raw_id):
                resource_id = clean(raw_id)
            if isinstance(item.get("region"), str):
                region = clean(item["region"], 64)

        # Rule 3: a record that can't be evaluated is CANNOT_SCAN, with a warning.
        try:
            if not isinstance(item, dict):
                raise MalformedResource("resource is not an object")
            if resource_id is None:
                raise MalformedResource(f"resource has no valid {check.resource_id_field}")
            outcome = check.evaluate(item, context)
        except MalformedResource as exc:
            reason = clean(str(exc), 500)
            log.warning(
                "%s on %s/%s #%d: cannot scan: %s",
                check.id,
                account_id,
                check.collection,
                index,
                reason,
            )
            return self._finding(
                check,
                account_id,
                region,
                resource_id,
                Status.CANNOT_SCAN,
                f"Malformed resource: {reason}",
            )
        except Exception:
            log.exception("%s crashed on %s/%s #%d", check.id, account_id, check.collection, index)
            return self._finding(
                check,
                account_id,
                region,
                resource_id,
                Status.CANNOT_SCAN,
                "Check failed unexpectedly while evaluating this resource",
            )

        return self._finding(
            check, account_id, region, resource_id, outcome.status, clean(outcome.details, 2000)
        )

    @staticmethod
    def _finding(
        check: Check,
        account_id: str,
        region: str | None,
        resource_id: str | None,
        status: Status,
        details: str,
    ) -> Finding:
        return Finding(
            check_id=check.id,
            title=check.title,
            provider=check.provider,
            account_id=account_id,
            region=region,
            resource_id=resource_id,
            status=status,
            severity=check.severity.value,
            details=details,
        )
