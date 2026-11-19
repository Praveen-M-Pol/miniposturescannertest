from __future__ import annotations

from typing import Any

import pytest

from app.scanner.registry import MalformedResource, Status
from tests.helpers import run_check


class TestStoragePublicBlob:
    def test_pass(self) -> None:
        r = run_check("AZ-STG-01", {"name": "s", "allow_blob_public_access": False})
        assert r.status is Status.PASS

    def test_fail(self) -> None:
        r = run_check("AZ-STG-01", {"name": "s", "allow_blob_public_access": True})
        assert r.status is Status.FAIL
        assert "allow_blob_public_access" in r.details

    def test_cannot_scan(self) -> None:
        with pytest.raises(MalformedResource):
            run_check("AZ-STG-01", {"name": "s", "allow_blob_public_access": "false"})


def nsg(*rules: dict[str, Any]) -> dict[str, Any]:
    return {"name": "nsg", "rules": list(rules)}


def nsg_rule(**overrides: Any) -> dict[str, Any]:
    base = {
        "name": "r1",
        "direction": "Inbound",
        "access": "Allow",
        "protocol": "Tcp",
        "source": "*",
        "destination_ports": "22",
    }
    return {**base, **overrides}


class TestNsgAdminPorts:
    def test_pass_https_from_internet(self) -> None:
        r = run_check("AZ-NSG-01", nsg(nsg_rule(source="Internet", destination_ports="443")))
        assert r.status is Status.PASS

    @pytest.mark.parametrize("source", ["*", "Internet", "Any", "0.0.0.0/0", "::/0"])
    def test_fail_ssh_from_internet_sources(self, source: str) -> None:
        r = run_check("AZ-NSG-01", nsg(nsg_rule(name="allow-ssh", source=source)))
        assert r.status is Status.FAIL
        assert "allow-ssh" in r.details and "SSH/22" in r.details

    def test_fail_port_range_containing_rdp(self) -> None:
        r = run_check(
            "AZ-NSG-01",
            nsg(nsg_rule(protocol="*", source="0.0.0.0/0", destination_ports="3380-3400")),
        )
        assert r.status is Status.FAIL
        assert "ports 3380-3400" in r.details and "RDP/3389" in r.details

    def test_fail_wildcard_ports(self) -> None:
        r = run_check("AZ-NSG-01", nsg(nsg_rule(destination_ports="*")))
        assert r.status is Status.FAIL

    def test_pass_deny_rule(self) -> None:
        r = run_check("AZ-NSG-01", nsg(nsg_rule(access="Deny", source="Internet")))
        assert r.status is Status.PASS

    def test_pass_outbound_rule(self) -> None:
        r = run_check("AZ-NSG-01", nsg(nsg_rule(direction="Outbound")))
        assert r.status is Status.PASS

    def test_pass_service_tag_source(self) -> None:
        r = run_check("AZ-NSG-01", nsg(nsg_rule(source="VirtualNetwork")))
        assert r.status is Status.PASS

    def test_pass_private_cidr_source(self) -> None:
        r = run_check("AZ-NSG-01", nsg(nsg_rule(source="10.0.0.0/8")))
        assert r.status is Status.PASS

    def test_fail_comma_separated_ports(self) -> None:
        r = run_check("AZ-NSG-01", nsg(nsg_rule(destination_ports="80,443,3389")))
        assert r.status is Status.FAIL
        assert "RDP/3389" in r.details

    def test_cannot_scan_bad_port(self) -> None:
        with pytest.raises(MalformedResource):
            run_check("AZ-NSG-01", nsg(nsg_rule(destination_ports="ssh")))

    def test_cannot_scan_missing_direction(self) -> None:
        bad = nsg_rule()
        del bad["direction"]
        with pytest.raises(MalformedResource):
            run_check("AZ-NSG-01", nsg(bad))
