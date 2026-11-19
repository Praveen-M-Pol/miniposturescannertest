"""Pydantic request/response models (the API contract)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_serializer

ScanStatusLiteral = Literal["RUNNING", "COMPLETED", "FAILED"]
FindingStatusLiteral = Literal["PASS", "FAIL", "CANNOT_SCAN"]
SeverityLiteral = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


MAX_ACCOUNTS_PER_SCAN = 100
AccountId = Annotated[str, StringConstraints(min_length=1, max_length=256)]


class ScanCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_ids: list[AccountId] | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_ACCOUNTS_PER_SCAN,
        description="Accounts to scan. Omit to scan every account; an empty list is rejected.",
    )


class StatusCounts(BaseModel):
    PASS: int = 0
    FAIL: int = 0
    CANNOT_SCAN: int = 0


class SeverityCounts(BaseModel):
    CRITICAL: int = 0
    HIGH: int = 0
    MEDIUM: int = 0
    LOW: int = 0


class AccountSummary(BaseModel):
    account_id: str
    name: str
    provider: str
    score: float | None
    counts_by_status: StatusCounts
    fail_counts_by_severity: SeverityCounts


class ScanSummary(BaseModel):
    id: str
    status: ScanStatusLiteral
    started_at: datetime
    finished_at: datetime | None
    account_ids: list[str]
    score: float | None
    counts_by_status: StatusCounts
    error: str | None = None

    @field_serializer("started_at", "finished_at")
    def _utc(self, value: datetime | None) -> str | None:
        value = as_utc(value)
        return value.isoformat().replace("+00:00", "Z") if value else None


class ScanDetail(ScanSummary):
    fail_counts_by_severity: SeverityCounts
    accounts: list[AccountSummary]


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    scan_id: str
    check_id: str
    title: str
    provider: str
    account_id: str
    region: str | None
    resource_id: str | None
    status: FindingStatusLiteral
    severity: SeverityLiteral
    details: str


class FindingsPage(BaseModel):
    items: list[FindingOut]
    total: int
    page: int
    page_size: int


class CheckOut(BaseModel):
    id: str
    title: str
    severity: SeverityLiteral
    provider: str
    collection: str
    resource_id_field: str


class Health(BaseModel):
    status: Literal["ok"] = "ok"
