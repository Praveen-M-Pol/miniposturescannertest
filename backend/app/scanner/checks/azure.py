"""Azure checks."""

from __future__ import annotations

from typing import Any

from app.scanner import netutils
from app.scanner.helpers import (
    evaluate_items,
    require_bool,
    require_dict,
    require_list,
    require_str,
)
from app.scanner.netutils import label
from app.scanner.registry import (
    CheckResult,
    MalformedResource,
    ScanContext,
    Severity,
    failed,
    passed,
    register,
)


@register(
    id="AZ-STG-01",
    title="Storage account blocks public blob access",
    severity=Severity.HIGH,
    provider="azure",
    collection="storage_accounts",
    resource_id_field="name",
)
def storage_blocks_public_blob_access(account: dict[str, Any], _: ScanContext) -> CheckResult:
    if require_bool(account, "allow_blob_public_access"):
        return failed("allow_blob_public_access is true: containers can be made publicly readable")
    return passed("Public blob access is disabled")


def _sources(rule: dict[str, Any]) -> list[Any]:
    source = rule.get("source")
    if isinstance(source, list):
        return source
    if isinstance(source, str):
        return [source]
    raise MalformedResource("source must be a string or list")


@register(
    id="AZ-NSG-01",
    title="NSG doesn't expose SSH or RDP to the internet",
    severity=Severity.CRITICAL,
    provider="azure",
    collection="network_security_groups",
    resource_id_field="name",
)
def nsg_no_admin_ports_from_internet(nsg: dict[str, Any], _: ScanContext) -> CheckResult:
    rules = require_list(nsg, "rules", default=[])

    def evaluate(rule: Any, index: int) -> list[str]:
        rule = require_dict(rule, "rule")
        # Only inbound Allow rules can expose anything; Deny and Outbound rules can't.
        if require_str(rule, "direction").strip().lower() != "inbound":
            return []
        if require_str(rule, "access").strip().lower() != "allow":
            return []
        protocol = netutils.normalize_protocol(rule.get("protocol"))
        if not netutils.is_relevant_protocol(protocol):
            return []
        port_ranges = netutils.parse_port_list(rule.get("destination_ports"))
        exposed = sorted({p for r in port_ranges for p in netutils.admin_ports_in(r)})
        if not exposed:
            return []
        internet = [s for s in _sources(rule) if netutils.is_internet_azure_source(s)]
        if not internet:
            return []
        name = label(rule.get("name") or f"#{index}")
        ports = ", ".join(netutils.describe_ports(r) for r in port_ranges)
        proto_text = "any protocol" if netutils.is_all_protocols(protocol) else protocol.upper()
        return [
            f"Rule '{name}' (Inbound Allow) permits {proto_text} on {ports} "
            f"from {', '.join(label(s) for s in internet)} (exposes {', '.join(exposed)})"
        ]

    return evaluate_items(
        rules,
        evaluate,
        label="rule",
        pass_details="No inbound Allow rule exposes SSH (22) or RDP (3389) to the internet",
    )
