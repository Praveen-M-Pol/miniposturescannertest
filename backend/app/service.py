"""Scan lifecycle: create, run in the background, persist, and query."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, insert, select, update

from app.config import Settings
from app.db import Database
from app.models import Finding, Scan, ScanStatus
from app.scanner import Inventory, InventoryError, Scanner, load_inventory, registry
from app.scanner.registry import SEVERITY_RANK, STATUS_RANK, Severity
from app.scoring import empty_severity_counts, empty_status_counts, summarize

log = logging.getLogger(__name__)

FILTER_COLUMNS = ("status", "severity", "provider", "account_id", "check_id")

# Messages stored on a FAILED scan are shown to every client: keep them generic.
# The specific cause (paths, parser errors, tracebacks) goes to the server log only.
SNAPSHOT_UNREADABLE = "The inventory snapshot could not be read. See the API logs for details."
INTERNAL_ERROR = "The scan failed because of an internal error. See the API logs for details."
INTERRUPTED = "Interrupted: the API restarted while the scan was running"


class UnknownAccountsError(ValueError):
    def __init__(self, unknown: list[str]) -> None:
        super().__init__(f"Unknown account IDs: {', '.join(unknown)}")
        self.unknown = unknown


class TooManyScansError(RuntimeError):
    def __init__(self, limit: int) -> None:
        super().__init__(f"{limit} scan(s) are already running; try again when one finishes")
        self.limit = limit


def utcnow() -> datetime:
    # Naive UTC for storage; see models.Scan.started_at.
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ScanService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        # Scans run on their own small pool, never on the web server's request
        # threads, so a burst of scans can't stall the rest of the API.
        self._executor = ThreadPoolExecutor(
            max_workers=settings.max_concurrent_scans, thread_name_prefix="scan-job"
        )
        self._active = 0
        self._active_lock = threading.Lock()
        self._inventory_cache: tuple[tuple[str, int, int], Inventory] | None = None
        self._inventory_lock = threading.Lock()

    # -- snapshot ----------------------------------------------------------

    def inventory(self) -> Inventory:
        """The parsed snapshot, re-parsed only when the file changes (mtime/size)."""
        path = Path(self.settings.inventory_path)
        try:
            stat = path.stat()
        except OSError:
            return load_inventory(path)  # raises the appropriate InventoryError
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        with self._inventory_lock:
            if self._inventory_cache and self._inventory_cache[0] == key:
                return self._inventory_cache[1]
        parsed = load_inventory(path)
        with self._inventory_lock:
            self._inventory_cache = (key, parsed)
        return parsed

    # -- lifecycle ---------------------------------------------------------

    def start_scan(self, account_ids: list[str] | None) -> Scan:
        """Create a scan and run it on the scan pool. Enforces the concurrency cap."""
        with self._active_lock:
            if self._active >= self.settings.max_concurrent_scans:
                raise TooManyScansError(self.settings.max_concurrent_scans)
            self._active += 1
        try:
            scan = self.create_scan(account_ids)
            self._executor.submit(self._run_and_release, scan.id, scan.account_ids or None)
        except BaseException:
            self._release()
            raise
        return scan

    def _run_and_release(self, scan_id: str, account_ids: list[str] | None) -> None:
        try:
            self.run_scan(scan_id, account_ids)
        finally:
            self._release()

    def _release(self) -> None:
        with self._active_lock:
            self._active -= 1

    @property
    def active_scans(self) -> int:
        with self._active_lock:
            return self._active

    def wait_until_idle(self, timeout: float = 10.0) -> bool:
        """Block until no scan is running (used by tests and graceful shutdown)."""
        deadline = time.monotonic() + timeout
        while self.active_scans and time.monotonic() < deadline:
            time.sleep(0.01)
        return self.active_scans == 0

    def shutdown(self) -> None:
        # Running scans are abandoned; recover_interrupted_scans() fails them on next start.
        self._executor.shutdown(wait=False, cancel_futures=True)

    def recover_interrupted_scans(self) -> int:
        """Scans left RUNNING by a crash or restart can never finish: mark them FAILED."""
        with self.db.session() as session:
            result = session.execute(
                update(Scan)
                .where(Scan.status == ScanStatus.RUNNING)
                .values(
                    status=ScanStatus.FAILED,
                    finished_at=utcnow(),
                    error=INTERRUPTED,
                )
            )
            # UPDATE returns a CursorResult; the generic Result type doesn't declare rowcount.
            return int(getattr(result, "rowcount", 0) or 0)

    def create_scan(self, account_ids: list[str] | None) -> Scan:
        """Validate the request and insert a RUNNING scan.

        Raises UnknownAccountsError for IDs not in the inventory. If the
        inventory itself can't be read, the scan is still created and then
        FAILs in the background, which is how "the whole scan crashes" shows up.
        """
        requested = list(dict.fromkeys(account_ids)) if account_ids else None
        try:
            known = self.inventory().account_ids
        except Exception:
            # Any failure (missing file, bad JSON, absurd nesting, ...) means the
            # scan is created and then FAILs in the background, never a 500 here.
            log.warning("Inventory unavailable while creating a scan", exc_info=True)
            known = None
        if requested is not None and known is not None:
            known_set = set(known)
            unknown = [a for a in requested if a not in known_set]
            if unknown:
                raise UnknownAccountsError(unknown)
        selected = requested if requested is not None else (known or [])

        scan = Scan(
            id=str(uuid.uuid4()),
            status=ScanStatus.RUNNING,
            started_at=utcnow(),
            account_ids=selected,
        )
        with self.db.session() as session:
            session.add(scan)
        return scan

    def run_scan(self, scan_id: str, account_ids: list[str] | None) -> None:
        """Run the scan and persist its findings. Runs on the scan pool."""
        try:
            inventory = self.inventory()
            scanner = Scanner(registry, max_workers=self.settings.max_workers)
            results = scanner.scan(inventory, account_ids or None)
            summary = summarize(results)
            rows = [_finding_row(scan_id, f) for r in results for f in r.findings]
            with self.db.session() as session:
                if rows:
                    session.execute(insert(Finding), rows)
                scan = session.get(Scan, scan_id)
                if scan is None:
                    return
                scan.status = ScanStatus.COMPLETED
                scan.finished_at = utcnow()
                scan.summary = summary
                scan.account_ids = [r.account_id for r in results]
            log.info("Scan %s completed: %d findings", scan_id, len(rows))
            self.prune_old_scans()
        except InventoryError as exc:
            log.error("Scan %s failed: snapshot unreadable: %s", scan_id, exc)
            self._mark_failed(scan_id, SNAPSHOT_UNREADABLE)
        except Exception:
            log.exception("Scan %s crashed", scan_id)
            self._mark_failed(scan_id, INTERNAL_ERROR)

    def prune_old_scans(self) -> int:
        """Keep only the newest `max_scans_retained` finished scans (findings cascade)."""
        keep = self.settings.max_scans_retained
        with self.db.session() as session:
            stale = session.scalars(
                select(Scan.id)
                .where(Scan.status != ScanStatus.RUNNING)
                .order_by(Scan.started_at.desc(), Scan.id)
                .offset(keep)
            ).all()
            if not stale:
                return 0
            session.execute(delete(Finding).where(Finding.scan_id.in_(stale)))
            session.execute(delete(Scan).where(Scan.id.in_(stale)))
        log.info("Pruned %d old scan(s)", len(stale))
        return len(stale)

    def _mark_failed(self, scan_id: str, message: str) -> None:
        with self.db.session() as session:
            scan = session.get(Scan, scan_id)
            if scan is not None:
                scan.status = ScanStatus.FAILED
                scan.finished_at = utcnow()
                scan.error = message[:1000]

    # -- queries -----------------------------------------------------------

    def list_scans(self) -> list[Scan]:
        with self.db.session() as session:
            return list(session.scalars(select(Scan).order_by(Scan.started_at.desc(), Scan.id)))

    def get_scan(self, scan_id: str) -> Scan | None:
        with self.db.session() as session:
            return session.get(Scan, scan_id)

    def list_findings(
        self,
        scan_id: str,
        filters: dict[str, str | None],
        page: int,
        page_size: int,
    ) -> tuple[list[Finding], int]:
        with self.db.session() as session:
            query = select(Finding).where(Finding.scan_id == scan_id)
            for name in FILTER_COLUMNS:
                value = filters.get(name)
                if value is not None and value.strip() != "":
                    column = getattr(Finding, name)
                    query = query.where(func.lower(column) == value.strip().lower())
            total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
            rows = session.scalars(
                query.order_by(
                    Finding.status_rank,
                    Finding.severity_rank,
                    Finding.check_id,
                    # NULL resource IDs (collection-level CANNOT_SCAN) sort first.
                    Finding.resource_id.is_not(None),
                    Finding.resource_id,
                    Finding.account_id,
                    Finding.id,
                )
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
            return list(rows), total


def _finding_row(scan_id: str, f: Any) -> dict[str, Any]:
    return {
        "scan_id": scan_id,
        "check_id": f.check_id,
        "title": f.title,
        "provider": f.provider,
        "account_id": f.account_id,
        "region": f.region,
        "resource_id": f.resource_id,
        "status": f.status.value,
        "severity": f.severity,
        "details": f.details,
        "status_rank": STATUS_RANK[f.status],
        "severity_rank": SEVERITY_RANK[Severity(f.severity)],
    }


def scan_summary_fields(scan: Scan) -> dict[str, Any]:
    summary = scan.summary or {}
    return {
        "id": scan.id,
        "status": scan.status,
        "started_at": scan.started_at,
        "finished_at": scan.finished_at,
        "account_ids": scan.account_ids or [],
        "score": summary.get("score"),
        "counts_by_status": summary.get("counts_by_status") or empty_status_counts(),
        "error": scan.error,
    }


def scan_detail_fields(scan: Scan) -> dict[str, Any]:
    summary = scan.summary or {}
    return {
        **scan_summary_fields(scan),
        "fail_counts_by_severity": summary.get("fail_counts_by_severity")
        or empty_severity_counts(),
        "accounts": summary.get("accounts") or [],
    }
