"""HTTP routes. Thin: validation lives in schemas, logic in ScanService."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status

from app.scanner import registry
from app.schemas import (
    CheckOut,
    FindingOut,
    FindingsPage,
    Health,
    ScanCreate,
    ScanDetail,
    ScanSummary,
)
from app.security import require_api_key
from app.service import (
    ScanService,
    TooManyScansError,
    UnknownAccountsError,
    scan_detail_fields,
    scan_summary_fields,
)

router = APIRouter(prefix="/api")


def get_service(request: Request) -> ScanService:
    return request.app.state.service


@router.get("/health", response_model=Health)
def health() -> Health:
    return Health()


@router.get("/checks", response_model=list[CheckOut])
def list_checks() -> list[CheckOut]:
    return [
        CheckOut(
            id=c.id,
            title=c.title,
            severity=c.severity.value,
            provider=c.provider,
            collection=c.collection,
            resource_id_field=c.resource_id_field,
        )
        for c in registry.all()
    ]


@router.post(
    "/scans",
    response_model=ScanSummary,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_api_key)],
    responses={
        401: {"description": "Missing or invalid X-API-Key"},
        422: {"description": "Empty list or unknown account ID"},
        429: {"description": "Too many scans already running"},
    },
)
def start_scan(
    body: ScanCreate | None = Body(default=None),
    service: ScanService = Depends(get_service),
) -> ScanSummary:
    account_ids = body.account_ids if body else None
    try:
        scan = service.start_scan(account_ids)
    except UnknownAccountsError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    except TooManyScansError as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc), headers={"Retry-After": "5"}
        ) from exc
    return ScanSummary(**scan_summary_fields(scan))


@router.get("/scans", response_model=list[ScanSummary])
def list_scans(service: ScanService = Depends(get_service)) -> list[ScanSummary]:
    return [ScanSummary(**scan_summary_fields(s)) for s in service.list_scans()]


@router.get("/scans/{scan_id}", response_model=ScanDetail)
def get_scan(scan_id: str, service: ScanService = Depends(get_service)) -> ScanDetail:
    scan = service.get_scan(scan_id)
    if scan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Scan not found")
    return ScanDetail(**scan_detail_fields(scan))


@router.get("/scans/{scan_id}/findings", response_model=FindingsPage)
def list_findings(
    scan_id: str,
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    severity: str | None = Query(default=None, max_length=32),
    provider: str | None = Query(default=None, max_length=32),
    account_id: str | None = Query(default=None, max_length=256),
    check_id: str | None = Query(default=None, max_length=64),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    service: ScanService = Depends(get_service),
) -> FindingsPage:
    if service.get_scan(scan_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Scan not found")
    filters = {
        "status": status_filter,
        "severity": severity,
        "provider": provider,
        "account_id": account_id,
        "check_id": check_id,
    }
    rows, total = service.list_findings(scan_id, filters, page, page_size)
    return FindingsPage(
        items=[FindingOut.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
