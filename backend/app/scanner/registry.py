"""The check registry.

A check is a plain function that evaluates ONE resource and returns a
:class:`CheckResult`. It is attached to the registry with the :func:`register`
decorator, which also records its metadata (ID, title, severity, provider,
collection and resource-ID field). The engine discovers checks only through
the registry, so adding a check never needs edits anywhere else.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any


class Status(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    CANNOT_SCAN = "CANNOT_SCAN"


class Severity(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


# Lower rank sorts first (API ordering: FAIL, CANNOT_SCAN, PASS; CRITICAL..LOW).
STATUS_RANK: dict[Status, int] = {Status.FAIL: 0, Status.CANNOT_SCAN: 1, Status.PASS: 2}
SEVERITY_RANK: dict[Severity, int] = {
    Severity.CRITICAL: 0,
    Severity.HIGH: 1,
    Severity.MEDIUM: 2,
    Severity.LOW: 3,
}


class MalformedResource(Exception):
    """Raised by a check when a resource's fields can't be evaluated.

    The engine turns it into a CANNOT_SCAN finding whose details are the
    exception message, so the message must say what is wrong.
    """


@dataclass(frozen=True)
class CheckResult:
    status: Status
    details: str


def passed(details: str = "") -> CheckResult:
    return CheckResult(Status.PASS, details)


def failed(details: str) -> CheckResult:
    return CheckResult(Status.FAIL, details)


@dataclass(frozen=True)
class ScanContext:
    """Information shared by every check in a scan."""

    snapshot_taken_at: datetime


CheckFn = Callable[[dict[str, Any], ScanContext], CheckResult]


@dataclass(frozen=True)
class Check:
    id: str
    title: str
    severity: Severity
    provider: str
    collection: str
    resource_id_field: str
    evaluate: CheckFn


class CheckRegistry:
    def __init__(self) -> None:
        self._checks: dict[str, Check] = {}

    def add(self, check: Check) -> Check:
        if check.id in self._checks:
            raise ValueError(f"Duplicate check id: {check.id}")
        self._checks[check.id] = check
        return check

    def register(
        self,
        *,
        id: str,  # noqa: A002 - mirrors the catalog's "Check ID"
        title: str,
        severity: Severity,
        provider: str,
        collection: str,
        resource_id_field: str,
    ) -> Callable[[CheckFn], CheckFn]:
        """Decorator form of :meth:`add`."""

        def decorator(fn: CheckFn) -> CheckFn:
            self.add(
                Check(
                    id=id,
                    title=title,
                    severity=severity,
                    provider=provider.lower(),
                    collection=collection,
                    resource_id_field=resource_id_field,
                    evaluate=fn,
                )
            )
            return fn

        return decorator

    def all(self) -> list[Check]:
        return sorted(self._checks.values(), key=lambda c: c.id)

    def for_provider(self, provider: str) -> list[Check]:
        return [c for c in self.all() if c.provider == provider]

    def get(self, check_id: str) -> Check | None:
        return self._checks.get(check_id)

    def __len__(self) -> int:
        return len(self._checks)


# The default, process-wide registry. Checks in app/scanner/checks register here.
registry = CheckRegistry()
register = registry.register
