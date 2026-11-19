"""AWS checks."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from app.scanner import netutils
from app.scanner.helpers import (
    evaluate_items,
    parse_timestamp,
    require_bool,
    require_dict,
    require_list,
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

PUBLIC_ACCESS_BLOCK_FLAGS = (
    "block_public_acls",
    "ignore_public_acls",
    "block_public_policy",
    "restrict_public_buckets",
)
MAX_KEY_AGE = timedelta(days=90)


@register(
    id="AWS-S3-01",
    title="S3 bucket blocks public access",
    severity=Severity.HIGH,
    provider="aws",
    collection="s3_buckets",
    resource_id_field="name",
)
def s3_blocks_public_access(bucket: dict[str, Any], _: ScanContext) -> CheckResult:
    block = bucket.get("public_access_block")
    if block is None:
        return failed("No S3 Block Public Access configuration (public_access_block is null)")
    block = require_dict(block, "public_access_block")

    disabled = []
    for flag in PUBLIC_ACCESS_BLOCK_FLAGS:
        value = block.get(flag)
        if value is True:
            continue
        if value is None or value is False:
            disabled.append(flag)
        else:
            raise MalformedResource(
                f"public_access_block.{flag} must be true or false, got {show(value)}"
            )
    if disabled:
        return failed(f"Block Public Access settings not enabled: {', '.join(disabled)}")
    return passed("All four Block Public Access settings are enabled")


@register(
    id="AWS-EC2-01",
    title="Security group doesn't expose SSH or RDP to the internet",
    severity=Severity.CRITICAL,
    provider="aws",
    collection="security_groups",
    resource_id_field="group_id",
)
def sg_no_admin_ports_from_internet(group: dict[str, Any], _: ScanContext) -> CheckResult:
    rules = require_list(group, "ingress", default=[])

    def evaluate(rule: Any, index: int) -> list[str]:
        rule = require_dict(rule, "ingress rule")
        protocol = netutils.normalize_protocol(rule.get("protocol"))
        if not netutils.is_relevant_protocol(protocol):
            return []
        if netutils.is_all_protocols(protocol):
            ports, proto_text = netutils.ALL_PORTS, "all traffic"
        else:
            low = netutils.parse_port(rule.get("from_port"), "from_port")
            high = netutils.parse_port(rule.get("to_port"), "to_port")
            if low > high:
                raise MalformedResource(f"from_port {low} is greater than to_port {high}")
            ports, proto_text = (low, high), protocol
        exposed = netutils.admin_ports_in(ports)
        if not exposed:
            return []
        cidrs = require_list(rule, "cidrs", default=[])
        return [
            f"Ingress rule #{index} allows {proto_text} on {netutils.describe_ports(ports)} "
            f"from {label(cidr)} (exposes {', '.join(exposed)})"
            for cidr in cidrs
            if netutils.is_internet_cidr(cidr)
        ]

    return evaluate_items(
        rules,
        evaluate,
        label="ingress rule",
        pass_details="No ingress rule exposes SSH (22) or RDP (3389) to 0.0.0.0/0 or ::/0",
    )


@register(
    id="AWS-IAM-01",
    title="Console users have MFA",
    severity=Severity.HIGH,
    provider="aws",
    collection="iam_users",
    resource_id_field="user_name",
)
def iam_console_users_have_mfa(user: dict[str, Any], _: ScanContext) -> CheckResult:
    if not require_bool(user, "console_access"):
        return passed("User has no console access, so console MFA does not apply")
    if not require_bool(user, "mfa_enabled"):
        return failed("Console access is enabled but MFA is not")
    return passed("Console access is protected by MFA")


@register(
    id="AWS-IAM-02",
    title="No active access key is older than 90 days",
    severity=Severity.MEDIUM,
    provider="aws",
    collection="iam_users",
    resource_id_field="user_name",
)
def iam_no_old_active_keys(user: dict[str, Any], context: ScanContext) -> CheckResult:
    keys = require_list(user, "access_keys", default=[])

    def evaluate(key: Any, index: int) -> list[str]:
        key = require_dict(key, "access key")
        status = key.get("status")
        if not isinstance(status, str):
            raise MalformedResource(f"status must be a string, got {show(status)}")
        if status.strip().lower() != "active":
            return []
        created = parse_timestamp(key.get("created_at"), "created_at")
        age = context.snapshot_taken_at - created
        # "Older than 90 days" is strict: a key exactly 90 days old passes.
        if age <= MAX_KEY_AGE:
            return []
        key_id = label(key.get("key_id") or f"#{index}")
        return [
            f"Active access key {key_id} is {age.days} days old "
            f"(created {created.date().isoformat()}, limit is 90 days)"
        ]

    return evaluate_items(
        keys,
        evaluate,
        label="access key",
        pass_details="No active access key is older than 90 days",
    )


@register(
    id="AWS-RDS-01",
    title="RDS instance isn't publicly accessible",
    severity=Severity.HIGH,
    provider="aws",
    collection="rds_instances",
    resource_id_field="db_instance_id",
)
def rds_not_public(instance: dict[str, Any], _: ScanContext) -> CheckResult:
    if require_bool(instance, "publicly_accessible"):
        return failed("publicly_accessible is true: the instance has a public endpoint")
    return passed("Instance is not publicly accessible")
