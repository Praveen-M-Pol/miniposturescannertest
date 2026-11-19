"""Posture score and summary counts."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.scanner.engine import AccountResult, Finding
from app.scanner.registry import Severity, Status


def posture_score(passed: int, failed: int) -> float | None:
    """100 * PASS / (PASS + FAIL), rounded half-up to one decimal; None if no PASS/FAIL."""
    total = passed + failed
    if total == 0:
        return None
    value = Decimal(100 * passed) / Decimal(total)
    return float(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def empty_status_counts() -> dict[str, int]:
    return {s.value: 0 for s in Status}


def empty_severity_counts() -> dict[str, int]:
    return {s.value: 0 for s in Severity}


def _tally(findings: Iterable[Finding]) -> tuple[dict[str, int], dict[str, int]]:
    by_status = empty_status_counts()
    fails_by_severity = empty_severity_counts()
    for f in findings:
        by_status[f.status.value] += 1
        if f.status is Status.FAIL:
            fails_by_severity[f.severity] += 1
    return by_status, fails_by_severity


def summarize(results: list[AccountResult]) -> dict[str, Any]:
    """Build the summary stored on a completed scan (overall + per account)."""
    all_findings = [f for r in results for f in r.findings]
    by_status, by_severity = _tally(all_findings)
    accounts = []
    for r in results:
        a_status, a_severity = _tally(r.findings)
        accounts.append(
            {
                "account_id": r.account_id,
                "name": r.name,
                "provider": r.provider,
                "score": posture_score(a_status["PASS"], a_status["FAIL"]),
                "counts_by_status": a_status,
                "fail_counts_by_severity": a_severity,
            }
        )
    return {
        "score": posture_score(by_status["PASS"], by_status["FAIL"]),
        "counts_by_status": by_status,
        "fail_counts_by_severity": by_severity,
        "accounts": accounts,
    }
