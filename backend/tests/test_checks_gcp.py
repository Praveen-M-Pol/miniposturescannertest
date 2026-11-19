from __future__ import annotations

from typing import Any

import pytest

from app.scanner.registry import MalformedResource, Status
from tests.helpers import run_check


def bucket(members: list[Any], uniform: Any = True) -> dict[str, Any]:
    return {
        "name": "b",
        "uniform_bucket_level_access": uniform,
        "iam_bindings": [{"role": "roles/storage.objectViewer", "members": members}],
    }


class TestBucketNotPublic:
    def test_pass_private_members(self) -> None:
        assert run_check("GCP-GCS-01", bucket(["group:eng@example.com"])).status is Status.PASS

    @pytest.mark.parametrize("member", ["allUsers", "allAuthenticatedUsers"])
    def test_fail_public_members(self, member: str) -> None:
        r = run_check("GCP-GCS-01", bucket([member, "user:x@example.com"]))
        assert r.status is Status.FAIL
        assert member in r.details and "roles/storage.objectViewer" in r.details

    def test_pass_no_bindings(self) -> None:
        assert run_check("GCP-GCS-01", {"name": "b", "iam_bindings": []}).status is Status.PASS

    def test_cannot_scan(self) -> None:
        with pytest.raises(MalformedResource):
            run_check("GCP-GCS-01", {"name": "b", "iam_bindings": "allUsers"})


class TestUniformAccess:
    def test_pass(self) -> None:
        assert run_check("GCP-GCS-02", bucket([], uniform=True)).status is Status.PASS

    def test_fail(self) -> None:
        r = run_check("GCP-GCS-02", bucket([], uniform=False))
        assert r.status is Status.FAIL
        assert "uniform_bucket_level_access" in r.details

    def test_cannot_scan(self) -> None:
        with pytest.raises(MalformedResource):
            run_check("GCP-GCS-02", bucket([], uniform=None))


def fw(**overrides: Any) -> dict[str, Any]:
    base = {
        "name": "fw",
        "direction": "INGRESS",
        "disabled": False,
        "source_ranges": ["0.0.0.0/0"],
        "allowed": [{"IPProtocol": "tcp", "ports": ["22"]}],
    }
    return {**base, **overrides}


class TestFirewallAdminPorts:
    def test_fail_ssh_from_anywhere(self) -> None:
        r = run_check("GCP-VPC-01", fw(name="allow-ssh"))
        assert r.status is Status.FAIL
        assert "allow-ssh" in r.details and "0.0.0.0/0" in r.details and "SSH/22" in r.details

    def test_fail_rdp_ipv6(self) -> None:
        r = run_check(
            "GCP-VPC-01",
            fw(source_ranges=["::/0"], allowed=[{"IPProtocol": "tcp", "ports": ["3389"]}]),
        )
        assert r.status is Status.FAIL

    def test_pass_restricted_source(self) -> None:
        assert run_check("GCP-VPC-01", fw(source_ranges=["35.235.240.0/20"])).status is Status.PASS

    def test_pass_disabled_rule(self) -> None:
        r = run_check("GCP-VPC-01", fw(disabled=True, allowed=[{"IPProtocol": "all"}]))
        assert r.status is Status.PASS
        assert "disabled" in r.details

    def test_pass_egress_rule(self) -> None:
        r = run_check(
            "GCP-VPC-01",
            fw(direction="EGRESS", source_ranges=None, destination_ranges=["0.0.0.0/0"]),
        )
        assert r.status is Status.PASS

    def test_pass_range_without_admin_ports(self) -> None:
        r = run_check("GCP-VPC-01", fw(allowed=[{"IPProtocol": "tcp", "ports": ["8000-9000"]}]))
        assert r.status is Status.PASS

    def test_fail_range_with_admin_port(self) -> None:
        r = run_check("GCP-VPC-01", fw(allowed=[{"IPProtocol": "tcp", "ports": ["20-25"]}]))
        assert r.status is Status.FAIL

    def test_fail_all_protocols(self) -> None:
        r = run_check("GCP-VPC-01", fw(allowed=[{"IPProtocol": "all"}]))
        assert r.status is Status.FAIL
        assert "all ports" in r.details

    def test_fail_tcp_without_ports_means_all(self) -> None:
        assert run_check("GCP-VPC-01", fw(allowed=[{"IPProtocol": "tcp"}])).status is Status.FAIL

    def test_cannot_scan_bad_port(self) -> None:
        with pytest.raises(MalformedResource):
            run_check("GCP-VPC-01", fw(allowed=[{"IPProtocol": "tcp", "ports": ["twenty-two"]}]))

    def test_cannot_scan_disabled_not_bool(self) -> None:
        with pytest.raises(MalformedResource):
            run_check("GCP-VPC-01", fw(disabled="no"))

    def test_details_do_not_include_description_html(self) -> None:
        r = run_check("GCP-VPC-01", fw(description="<img src=x onerror=alert(1)>"))
        assert "<img" not in r.details
