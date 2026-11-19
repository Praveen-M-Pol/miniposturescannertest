from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import pytest

from app.scanner import InventoryError, Scanner, load_inventory
from app.scanner.inventory import parse_inventory
from app.scanner.registry import (
    CheckRegistry,
    ScanContext,
    Severity,
    Status,
    passed,
    registry,
)
from tests.helpers import REAL_INVENTORY, write_inventory


def inventory(*accounts: dict[str, Any]) -> dict[str, Any]:
    return {"snapshot_taken_at": "2026-10-01T00:00:00Z", "accounts": list(accounts)}


def aws_account(**overrides: Any) -> dict[str, Any]:
    base = {
        "provider": "aws",
        "account_id": "111",
        "name": "acct",
        "simulated_latency_ms": 0,
        "errors": {},
        "resources": {},
    }
    return {**base, **overrides}


def no_sleep(_: float) -> None:
    return None


def scan(data: dict[str, Any], **kwargs: Any):
    return Scanner(registry, sleep=no_sleep, **kwargs).scan(parse_inventory(data))


class TestRegistry:
    def test_all_ten_checks_registered(self) -> None:
        assert [c.id for c in registry.all()] == [
            "AWS-EC2-01",
            "AWS-IAM-01",
            "AWS-IAM-02",
            "AWS-RDS-01",
            "AWS-S3-01",
            "AZ-NSG-01",
            "AZ-STG-01",
            "GCP-GCS-01",
            "GCP-GCS-02",
            "GCP-VPC-01",
        ]

    def test_adding_a_check_needs_only_registration(self) -> None:
        local = CheckRegistry()

        @local.register(
            id="TEST-01",
            title="t",
            severity=Severity.LOW,
            provider="aws",
            collection="widgets",
            resource_id_field="id",
        )
        def _check(resource: dict[str, Any], _: ScanContext):
            return passed("ok")

        data = inventory(aws_account(resources={"widgets": [{"id": "w1"}]}))
        results = Scanner(local, sleep=no_sleep).scan(parse_inventory(data))
        assert [(f.check_id, f.resource_id, f.status) for f in results[0].findings] == [
            ("TEST-01", "w1", Status.PASS)
        ]

    def test_duplicate_id_rejected(self) -> None:
        local = CheckRegistry()
        decorator = local.register(
            id="X",
            title="t",
            severity=Severity.LOW,
            provider="aws",
            collection="c",
            resource_id_field="id",
        )
        decorator(lambda r, c: passed())
        with pytest.raises(ValueError):
            decorator(lambda r, c: passed())


class TestCannotScanRules:
    def test_errored_collection_gives_one_finding_per_check(self) -> None:
        results = scan(inventory(aws_account(errors={"iam_users": "AccessDenied"})))
        findings = results[0].findings
        assert sorted(f.check_id for f in findings) == ["AWS-IAM-01", "AWS-IAM-02"]
        for f in findings:
            assert f.status is Status.CANNOT_SCAN
            assert f.resource_id is None
            assert "AccessDenied" in f.details

    def test_missing_collection_gives_no_findings(self) -> None:
        assert scan(inventory(aws_account()))[0].findings == []

    def test_bad_record_does_not_stop_scan(self, caplog: pytest.LogCaptureFixture) -> None:
        groups = [
            {
                "group_id": "sg-bad",
                "ingress": [
                    {"protocol": "tcp", "from_port": "x", "to_port": 22, "cidrs": ["0.0.0.0/0"]}
                ],
            },
            "not even an object",
            {"name": "no-id", "ingress": []},
            {"group_id": "sg-ok", "ingress": []},
        ]
        with caplog.at_level(logging.WARNING):
            results = scan(inventory(aws_account(resources={"security_groups": groups})))
        statuses = [(f.resource_id, f.status) for f in results[0].findings]
        assert statuses == [
            ("sg-bad", Status.CANNOT_SCAN),
            (None, Status.CANNOT_SCAN),
            (None, Status.CANNOT_SCAN),
            ("sg-ok", Status.PASS),
        ]
        assert "cannot scan" in caplog.text

    def test_crashing_check_becomes_cannot_scan(self) -> None:
        local = CheckRegistry()

        @local.register(
            id="BOOM",
            title="t",
            severity=Severity.LOW,
            provider="aws",
            collection="widgets",
            resource_id_field="id",
        )
        def _boom(resource: dict[str, Any], _: ScanContext):
            raise RuntimeError("bug")

        data = inventory(aws_account(resources={"widgets": [{"id": "a"}, {"id": "b"}]}))
        findings = Scanner(local, sleep=no_sleep).scan(parse_inventory(data))[0].findings
        assert [f.status for f in findings] == [Status.CANNOT_SCAN, Status.CANNOT_SCAN]

    def test_collection_not_a_list(self) -> None:
        results = scan(inventory(aws_account(resources={"rds_instances": {"oops": 1}})))
        [finding] = results[0].findings
        assert finding.status is Status.CANNOT_SCAN and finding.resource_id is None

    def test_unknown_provider_has_no_checks(self) -> None:
        results = scan(
            inventory(aws_account(provider="oracle", resources={"s3_buckets": [{"name": "x"}]}))
        )
        assert results[0].findings == []


class TestInventoryLoading:
    def test_missing_file(self, tmp_path: Path) -> None:
        with pytest.raises(InventoryError, match="not found"):
            load_inventory(tmp_path / "nope.json")

    def test_invalid_json(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.json"
        path.write_text("{not json", encoding="utf-8")
        with pytest.raises(InventoryError, match="not valid JSON"):
            load_inventory(path)

    def test_bad_snapshot_time(self, tmp_path: Path) -> None:
        path = write_inventory(tmp_path / "i.json", {"snapshot_taken_at": "soon", "accounts": []})
        with pytest.raises(InventoryError):
            load_inventory(path)

    def test_broken_account_is_skipped(self) -> None:
        inv = parse_inventory(inventory({"provider": "aws"}, aws_account()))
        assert inv.account_ids == ["111"]


class TestConcurrency:
    def test_real_snapshot_scans_in_about_three_seconds(self) -> None:
        inv = load_inventory(REAL_INVENTORY)
        start = time.perf_counter()
        Scanner(registry, max_workers=4).scan(inv)
        elapsed = time.perf_counter() - start
        # Latencies are 1.5 + 3 + 1 + 2.5 = 8 s sequentially; the longest is 3 s.
        assert 2.9 <= elapsed < 4.0

    def test_worker_limit_is_respected(self) -> None:
        accounts = [aws_account(account_id=str(i), simulated_latency_ms=200) for i in range(4)]
        start = time.perf_counter()
        Scanner(registry, max_workers=2).scan(parse_inventory(inventory(*accounts)))
        # 4 accounts x 0.2 s on 2 workers = two waves.
        assert time.perf_counter() - start >= 0.39

    def test_results_keep_inventory_order(self) -> None:
        accounts = [
            aws_account(account_id="slow", simulated_latency_ms=100),
            aws_account(account_id="fast"),
        ]
        results = Scanner(registry).scan(parse_inventory(inventory(*accounts)))
        assert [r.account_id for r in results] == ["slow", "fast"]

    def test_select_accounts(self) -> None:
        accounts = [aws_account(account_id="a"), aws_account(account_id="b")]
        inv = parse_inventory(inventory(*accounts))
        results = Scanner(registry, sleep=no_sleep).scan(inv, ["b"])
        assert [r.account_id for r in results] == ["b"]
