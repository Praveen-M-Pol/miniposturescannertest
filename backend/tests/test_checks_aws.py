from __future__ import annotations

from typing import Any

import pytest

from app.scanner.registry import MalformedResource, Status
from tests.helpers import run_check

ALL_ON = {
    "block_public_acls": True,
    "ignore_public_acls": True,
    "block_public_policy": True,
    "restrict_public_buckets": True,
}


# --- AWS-S3-01 -------------------------------------------------------------


class TestS3BlocksPublicAccess:
    def test_pass_when_all_four_flags_on(self) -> None:
        r = run_check("AWS-S3-01", {"name": "b", "public_access_block": ALL_ON})
        assert r.status is Status.PASS

    def test_fail_names_the_disabled_flags(self) -> None:
        block = {**ALL_ON, "block_public_acls": False, "ignore_public_acls": False}
        r = run_check("AWS-S3-01", {"name": "b", "public_access_block": block})
        assert r.status is Status.FAIL
        assert "block_public_acls" in r.details and "ignore_public_acls" in r.details
        assert "block_public_policy" not in r.details

    def test_fail_when_block_is_null(self) -> None:
        r = run_check("AWS-S3-01", {"name": "b", "public_access_block": None})
        assert r.status is Status.FAIL
        assert "null" in r.details

    def test_missing_flag_counts_as_disabled(self) -> None:
        block = {k: v for k, v in ALL_ON.items() if k != "restrict_public_buckets"}
        r = run_check("AWS-S3-01", {"name": "b", "public_access_block": block})
        assert r.status is Status.FAIL
        assert "restrict_public_buckets" in r.details

    @pytest.mark.parametrize("block", ["yes", [], {**ALL_ON, "block_public_acls": "true"}])
    def test_cannot_scan_when_malformed(self, block: Any) -> None:
        with pytest.raises(MalformedResource):
            run_check("AWS-S3-01", {"name": "b", "public_access_block": block})


# --- AWS-EC2-01 ------------------------------------------------------------


def sg(*rules: dict[str, Any]) -> dict[str, Any]:
    return {"group_id": "sg-1", "ingress": list(rules)}


def rule(
    protocol: Any = "tcp", from_port: Any = 22, to_port: Any = 22, cidrs: list[Any] | None = None
) -> dict[str, Any]:
    return {
        "protocol": protocol,
        "from_port": from_port,
        "to_port": to_port,
        "cidrs": cidrs if cidrs is not None else ["0.0.0.0/0"],
    }


class TestSecurityGroupAdminPorts:
    def test_pass_https_open_to_world(self) -> None:
        r = run_check(
            "AWS-EC2-01", sg(rule(from_port=443, to_port=443, cidrs=["0.0.0.0/0", "::/0"]))
        )
        assert r.status is Status.PASS

    def test_fail_ssh_from_ipv4_anywhere(self) -> None:
        r = run_check("AWS-EC2-01", sg(rule()))
        assert r.status is Status.FAIL
        assert "port 22" in r.details and "0.0.0.0/0" in r.details and "SSH/22" in r.details

    def test_fail_ssh_from_ipv6_anywhere(self) -> None:
        r = run_check("AWS-EC2-01", sg(rule(cidrs=["::/0"])))
        assert r.status is Status.FAIL
        assert "::/0" in r.details

    def test_fail_port_range_containing_rdp(self) -> None:
        r = run_check("AWS-EC2-01", sg(rule(from_port=3000, to_port=3500)))
        assert r.status is Status.FAIL
        assert "ports 3000-3500" in r.details and "RDP/3389" in r.details

    def test_pass_port_range_just_outside(self) -> None:
        r = run_check("AWS-EC2-01", sg(rule(from_port=23, to_port=3388)))
        assert r.status is Status.PASS

    def test_fail_all_traffic_protocol(self) -> None:
        r = run_check("AWS-EC2-01", sg(rule(protocol="-1", from_port=None, to_port=None)))
        assert r.status is Status.FAIL
        assert "all traffic" in r.details

    def test_pass_ssh_from_private_cidr(self) -> None:
        r = run_check("AWS-EC2-01", sg(rule(cidrs=["203.0.113.0/24"])))
        assert r.status is Status.PASS

    def test_pass_udp_dns(self) -> None:
        r = run_check("AWS-EC2-01", sg(rule(protocol="udp", from_port=53, to_port=53)))
        assert r.status is Status.PASS

    def test_pass_icmp_ignored(self) -> None:
        r = run_check("AWS-EC2-01", sg(rule(protocol="icmp", from_port=-1, to_port=-1)))
        assert r.status is Status.PASS

    def test_pass_no_ingress(self) -> None:
        assert run_check("AWS-EC2-01", {"group_id": "sg-1", "ingress": []}).status is Status.PASS

    def test_cannot_scan_non_numeric_port(self) -> None:
        with pytest.raises(MalformedResource, match="twenty-two"):
            run_check("AWS-EC2-01", sg(rule(from_port="twenty-two")))

    def test_cannot_scan_invalid_cidr(self) -> None:
        with pytest.raises(MalformedResource):
            run_check("AWS-EC2-01", sg(rule(cidrs=["not-a-cidr"])))

    def test_confirmed_exposure_beats_unreadable_rule(self) -> None:
        r = run_check("AWS-EC2-01", sg(rule(from_port="bad"), rule()))
        assert r.status is Status.FAIL
        assert "could not evaluate" in r.details


# --- AWS-IAM-01 ------------------------------------------------------------


class TestConsoleMfa:
    def test_pass_console_with_mfa(self) -> None:
        r = run_check("AWS-IAM-01", {"user_name": "a", "console_access": True, "mfa_enabled": True})
        assert r.status is Status.PASS

    def test_fail_console_without_mfa(self) -> None:
        r = run_check(
            "AWS-IAM-01", {"user_name": "b", "console_access": True, "mfa_enabled": False}
        )
        assert r.status is Status.FAIL
        assert "MFA" in r.details

    def test_pass_no_console_access(self) -> None:
        r = run_check(
            "AWS-IAM-01", {"user_name": "c", "console_access": False, "mfa_enabled": False}
        )
        assert r.status is Status.PASS

    def test_cannot_scan_non_boolean(self) -> None:
        with pytest.raises(MalformedResource):
            run_check("AWS-IAM-01", {"user_name": "d", "console_access": "yes"})


# --- AWS-IAM-02 ------------------------------------------------------------


def user_with_keys(*keys: dict[str, Any]) -> dict[str, Any]:
    return {"user_name": "u", "access_keys": list(keys)}


def key(created_at: str, status: str = "Active", key_id: str = "k1") -> dict[str, Any]:
    return {"key_id": key_id, "status": status, "created_at": created_at}


class TestAccessKeyAge:
    def test_pass_key_exactly_90_days_old(self) -> None:
        # 2026-07-03 -> 2026-10-01 is exactly 90 days.
        r = run_check("AWS-IAM-02", user_with_keys(key("2026-07-03T00:00:00Z")))
        assert r.status is Status.PASS

    def test_fail_key_91_days_old(self) -> None:
        r = run_check("AWS-IAM-02", user_with_keys(key("2026-07-02T00:00:00Z", key_id="k-old")))
        assert r.status is Status.FAIL
        assert "k-old" in r.details and "91 days" in r.details

    def test_fail_one_second_over_90_days(self) -> None:
        r = run_check("AWS-IAM-02", user_with_keys(key("2026-07-02T23:59:59Z")))
        assert r.status is Status.FAIL

    def test_pass_old_key_is_inactive(self) -> None:
        r = run_check("AWS-IAM-02", user_with_keys(key("2020-01-01T00:00:00Z", status="Inactive")))
        assert r.status is Status.PASS

    def test_fail_reports_only_active_old_keys(self) -> None:
        r = run_check(
            "AWS-IAM-02",
            user_with_keys(
                key("2025-11-15T00:00:00Z", key_id="active-old"),
                key("2024-01-10T00:00:00Z", status="Inactive", key_id="inactive-old"),
            ),
        )
        assert r.status is Status.FAIL
        assert "active-old" in r.details and "inactive-old" not in r.details

    def test_pass_no_keys(self) -> None:
        assert run_check("AWS-IAM-02", user_with_keys()).status is Status.PASS

    def test_uses_snapshot_time_not_clock(self) -> None:
        # Far in the future relative to the snapshot: age is negative, so it passes.
        assert (
            run_check("AWS-IAM-02", user_with_keys(key("2030-01-01T00:00:00Z"))).status
            is Status.PASS
        )

    def test_cannot_scan_bad_date(self) -> None:
        with pytest.raises(MalformedResource, match="created_at"):
            run_check("AWS-IAM-02", user_with_keys(key("last tuesday")))


# --- AWS-RDS-01 ------------------------------------------------------------


class TestRdsPublic:
    def test_pass_private(self) -> None:
        r = run_check("AWS-RDS-01", {"db_instance_id": "db", "publicly_accessible": False})
        assert r.status is Status.PASS

    def test_fail_public(self) -> None:
        r = run_check("AWS-RDS-01", {"db_instance_id": "db", "publicly_accessible": True})
        assert r.status is Status.FAIL
        assert "publicly_accessible" in r.details

    def test_cannot_scan_missing_field(self) -> None:
        with pytest.raises(MalformedResource):
            run_check("AWS-RDS-01", {"db_instance_id": "db"})
