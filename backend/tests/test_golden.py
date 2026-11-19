"""End-to-end expectations for the exact data/inventory.json from the assignment."""

from __future__ import annotations

from app.scanner import Scanner, load_inventory, registry
from app.scanner.registry import Status
from app.scoring import posture_score, summarize
from tests.helpers import REAL_INVENTORY

P, F, C = Status.PASS, Status.FAIL, Status.CANNOT_SCAN

EXPECTED: dict[tuple[str, str, str | None], Status] = {
    # --- aws prod 123456789012
    ("123456789012", "AWS-S3-01", "example-corp-web-assets"): P,
    ("123456789012", "AWS-S3-01", "example-corp-public-downloads"): F,
    ("123456789012", "AWS-S3-01", "example-corp-logs"): F,
    ("123456789012", "AWS-EC2-01", "sg-0a1b2c3d4e5f60001"): P,
    ("123456789012", "AWS-EC2-01", "sg-0a1b2c3d4e5f60002"): F,
    ("123456789012", "AWS-EC2-01", "sg-0a1b2c3d4e5f60003"): F,
    ("123456789012", "AWS-EC2-01", "sg-0a1b2c3d4e5f60004"): F,
    ("123456789012", "AWS-EC2-01", "sg-0a1b2c3d4e5f60005"): P,
    ("123456789012", "AWS-EC2-01", "sg-0a1b2c3d4e5f60006"): F,
    ("123456789012", "AWS-EC2-01", "sg-0a1b2c3d4e5f60007"): P,
    ("123456789012", "AWS-IAM-01", "alice"): P,
    ("123456789012", "AWS-IAM-01", "bob"): F,
    ("123456789012", "AWS-IAM-01", "ci-deployer"): P,
    ("123456789012", "AWS-IAM-01", "reporting-bot"): P,
    ("123456789012", "AWS-IAM-01", "legacy-etl"): P,
    ("123456789012", "AWS-IAM-01", "former-contractor"): P,
    ("123456789012", "AWS-IAM-02", "alice"): P,
    ("123456789012", "AWS-IAM-02", "bob"): P,
    ("123456789012", "AWS-IAM-02", "ci-deployer"): P,
    ("123456789012", "AWS-IAM-02", "reporting-bot"): F,
    ("123456789012", "AWS-IAM-02", "legacy-etl"): F,
    ("123456789012", "AWS-IAM-02", "former-contractor"): P,
    ("123456789012", "AWS-RDS-01", "orders-db"): P,
    ("123456789012", "AWS-RDS-01", "analytics-replica"): F,
    # --- aws dev 210987654321
    ("210987654321", "AWS-S3-01", "example-corp-dev-artifacts"): P,
    ("210987654321", "AWS-S3-01", "example-corp-dev-scratch"): F,
    ("210987654321", "AWS-EC2-01", "sg-0b1c2d3e4f5a60001"): P,
    ("210987654321", "AWS-EC2-01", "sg-0b1c2d3e4f5a60002"): C,
    ("210987654321", "AWS-IAM-01", None): C,
    ("210987654321", "AWS-IAM-02", None): C,
    ("210987654321", "AWS-RDS-01", None): C,
    # --- azure
    ("8f14e45f-ceea-4e7a-9d3b-2f6c1a0b7d21", "AZ-STG-01", "examplecorpdata"): P,
    ("8f14e45f-ceea-4e7a-9d3b-2f6c1a0b7d21", "AZ-STG-01", "examplecorppublic"): F,
    ("8f14e45f-ceea-4e7a-9d3b-2f6c1a0b7d21", "AZ-STG-01", "examplecorpbackup"): P,
    ("8f14e45f-ceea-4e7a-9d3b-2f6c1a0b7d21", "AZ-NSG-01", "nsg-web"): P,
    ("8f14e45f-ceea-4e7a-9d3b-2f6c1a0b7d21", "AZ-NSG-01", "nsg-jumpbox"): F,
    ("8f14e45f-ceea-4e7a-9d3b-2f6c1a0b7d21", "AZ-NSG-01", "nsg-mgmt"): F,
    ("8f14e45f-ceea-4e7a-9d3b-2f6c1a0b7d21", "AZ-NSG-01", "nsg-locked"): P,
    # --- gcp
    ("example-corp-gcp", "GCP-GCS-01", "example-corp-public-site"): F,
    ("example-corp-gcp", "GCP-GCS-01", "example-corp-ml-data"): P,
    ("example-corp-gcp", "GCP-GCS-01", "example-corp-partner-share"): F,
    ("example-corp-gcp", "GCP-GCS-02", "example-corp-public-site"): P,
    ("example-corp-gcp", "GCP-GCS-02", "example-corp-ml-data"): F,
    ("example-corp-gcp", "GCP-GCS-02", "example-corp-partner-share"): P,
    ("example-corp-gcp", "GCP-VPC-01", "allow-ssh-from-iap"): P,
    ("example-corp-gcp", "GCP-VPC-01", "allow-rdp-anywhere"): F,
    ("example-corp-gcp", "GCP-VPC-01", "allow-all-disabled"): P,
    ("example-corp-gcp", "GCP-VPC-01", "allow-app-ports"): P,
    ("example-corp-gcp", "GCP-VPC-01", "allow-ssh-egress"): P,
}


def _results():
    return Scanner(registry, sleep=lambda _: None).scan(load_inventory(REAL_INVENTORY))


def test_every_finding_matches_expectation() -> None:
    actual = {
        (f.account_id, f.check_id, f.resource_id): f.status for r in _results() for f in r.findings
    }
    assert actual == EXPECTED


def test_summary_counts_and_scores() -> None:
    summary = summarize(_results())
    assert summary["counts_by_status"] == {"PASS": 27, "FAIL": 18, "CANNOT_SCAN": 4}
    assert summary["fail_counts_by_severity"] == {"CRITICAL": 7, "HIGH": 8, "MEDIUM": 2, "LOW": 1}
    assert summary["score"] == 60.0
    assert {a["account_id"]: a["score"] for a in summary["accounts"]} == {
        "123456789012": 58.3,
        "210987654321": 66.7,
        "8f14e45f-ceea-4e7a-9d3b-2f6c1a0b7d21": 57.1,
        "example-corp-gcp": 63.6,
    }


def test_fail_details_are_actionable() -> None:
    by_key = {(f.check_id, f.resource_id): f.details for r in _results() for f in r.findings}
    assert "0.0.0.0/0" in by_key[("AWS-EC2-01", "sg-0a1b2c3d4e5f60002")]
    assert "3000-3500" in by_key[("AWS-EC2-01", "sg-0a1b2c3d4e5f60003")]
    assert "::/0" in by_key[("AWS-EC2-01", "sg-0a1b2c3d4e5f60004")]
    assert "allow-mgmt-range" in by_key[("AZ-NSG-01", "nsg-mgmt")]
    assert "example-key-0003" in by_key[("AWS-IAM-02", "reporting-bot")]
    assert "twenty-two" in by_key[("AWS-EC2-01", "sg-0b1c2d3e4f5a60002")]
    assert "allAuthenticatedUsers" in by_key[("GCP-GCS-01", "example-corp-partner-share")]


def test_posture_score_rules() -> None:
    assert posture_score(0, 0) is None
    assert posture_score(1, 0) == 100.0
    assert posture_score(0, 3) == 0.0
    assert posture_score(1, 2) == 33.3
    assert posture_score(2, 1) == 66.7
    assert posture_score(1, 7) == 12.5
