"""Google Cloud checks."""

from __future__ import annotations

from typing import Any

from app.scanner import netutils
from app.scanner.helpers import (
    evaluate_items,
    require_bool,
    require_dict,
    require_list,
    require_str,
    show,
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

PUBLIC_MEMBERS = frozenset({"allUsers", "allAuthenticatedUsers"})


@register(
    id="GCP-GCS-01",
    title="Bucket isn't public",
    severity=Severity.HIGH,
    provider="gcp",
    collection="gcs_buckets",
    resource_id_field="name",
)
def gcs_not_public(bucket: dict[str, Any], _: ScanContext) -> CheckResult:
    bindings = require_list(bucket, "iam_bindings", default=[])

    def evaluate(binding: Any, index: int) -> list[str]:
        binding = require_dict(binding, "IAM binding")
        role = label(binding.get("role") or f"binding #{index}")
        members = require_list(binding, "members", default=[])
        public = [m for m in members if isinstance(m, str) and m in PUBLIC_MEMBERS]
        return [f"Role {role} is granted to {m}" for m in public]

    return evaluate_items(
        bindings,
        evaluate,
        label="IAM binding",
        pass_details="No IAM binding grants access to allUsers or allAuthenticatedUsers",
    )


@register(
    id="GCP-GCS-02",
    title="Bucket uses uniform bucket-level access",
    severity=Severity.LOW,
    provider="gcp",
    collection="gcs_buckets",
    resource_id_field="name",
)
def gcs_uniform_access(bucket: dict[str, Any], _: ScanContext) -> CheckResult:
    if not require_bool(bucket, "uniform_bucket_level_access"):
        return failed("uniform_bucket_level_access is false: object ACLs can grant access")
    return passed("Uniform bucket-level access is enabled")


@register(
    id="GCP-VPC-01",
    title="Firewall rule doesn't expose SSH or RDP to the internet",
    severity=Severity.CRITICAL,
    provider="gcp",
    collection="firewall_rules",
    resource_id_field="name",
)
def firewall_no_admin_ports_from_internet(rule: dict[str, Any], _: ScanContext) -> CheckResult:
    disabled = rule.get("disabled", False)
    if not isinstance(disabled, bool):
        raise MalformedResource(f"disabled must be true or false, got {show(disabled)}")
    if disabled:
        return passed("Rule is disabled")
    # GCP's default direction is INGRESS.
    if require_str(rule, "direction", "INGRESS").strip().upper() != "INGRESS":
        return passed("Egress rule: does not admit inbound traffic")

    sources = require_list(rule, "source_ranges", default=[])
    internet = [s for s in sources if netutils.is_internet_cidr(s)]
    if not internet:
        return passed("Rule does not allow traffic from 0.0.0.0/0 or ::/0")
    rule_name = label(rule.get("name"))
    source_text = ", ".join(label(s) for s in internet)

    def evaluate(entry: Any, _index: int) -> list[str]:
        entry = require_dict(entry, "allowed entry")
        protocol = netutils.normalize_protocol(entry.get("IPProtocol"))
        if not netutils.is_relevant_protocol(protocol):
            return []
        raw_ports = entry.get("ports")
        if netutils.is_all_protocols(protocol) or raw_ports is None:
            port_ranges = [netutils.ALL_PORTS]  # no "ports" means every port
        else:
            port_ranges = netutils.parse_port_list(raw_ports)
        problems = []
        for port_range in port_ranges:
            exposed = netutils.admin_ports_in(port_range)
            if exposed:
                ports_text = netutils.describe_ports(port_range)
                problems.append(
                    f"Rule '{rule_name}' allows {protocol} on {ports_text} "
                    f"from {source_text} (exposes {', '.join(exposed)})"
                )
        return problems

    return evaluate_items(
        require_list(rule, "allowed", default=[]),
        evaluate,
        label="allowed entry",
        pass_details="Rule does not open SSH (22) or RDP (3389)",
    )
