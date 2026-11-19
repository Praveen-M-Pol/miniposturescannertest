"""Tests for the security controls added after the security review."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.security import MIN_KEY_LENGTH, resolve_api_key
from tests.helpers import REAL_INVENTORY, TEST_API_KEY, write_inventory

MakeClient = Callable[..., TestClient]


def slow_inventory(tmp_path: Path, latency_ms: int = 400) -> Path:
    data = json.loads(REAL_INVENTORY.read_text(encoding="utf-8"))
    for account in data["accounts"]:
        account["simulated_latency_ms"] = latency_ms
    return write_inventory(tmp_path / "slow.json", data)


class TestApiKey:
    def test_missing_key_is_401(self, make_client: MakeClient) -> None:
        client = make_client(authenticated=False)
        response = client.post("/api/scans")
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "ApiKey"
        assert client.get("/api/scans").json() == []  # nothing was created

    def test_wrong_key_is_401(self, make_client: MakeClient) -> None:
        client = make_client(authenticated=False)
        response = client.post("/api/scans", headers={"X-API-Key": "x" * 40})
        assert response.status_code == 401

    def test_read_endpoints_do_not_need_a_key(self, make_client: MakeClient) -> None:
        client = make_client(authenticated=False)
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/scans").status_code == 200
        assert client.get("/api/checks").status_code == 200

    def test_key_is_generated_into_file_when_not_configured(self, tmp_path: Path) -> None:
        key_file = tmp_path / "secrets" / "api_key"
        settings = Settings(
            inventory_path="x", database_url="sqlite://", api_key_file=str(key_file)
        )
        first = resolve_api_key(settings)
        assert len(first) >= MIN_KEY_LENGTH
        assert key_file.read_text(encoding="utf-8").strip() == first
        assert resolve_api_key(settings) == first  # stable across restarts

    def test_short_configured_key_is_rejected(self) -> None:
        settings = Settings(inventory_path="x", database_url="sqlite://", api_key="short")
        with pytest.raises(ValueError):
            resolve_api_key(settings)


class TestConcurrencyCap:
    def test_extra_scans_get_429(self, make_client: MakeClient, tmp_path: Path) -> None:
        client = make_client(inventory_path=slow_inventory(tmp_path), max_concurrent_scans=1)
        assert client.post("/api/scans").status_code == 202
        rejected = client.post("/api/scans")
        assert rejected.status_code == 429
        assert rejected.headers["retry-after"] == "5"
        assert client.app.state.service.wait_until_idle(timeout=10)
        assert client.post("/api/scans").status_code == 202  # capacity is released

    def test_running_scans_do_not_block_other_requests(
        self, make_client: MakeClient, tmp_path: Path
    ) -> None:
        client = make_client(inventory_path=slow_inventory(tmp_path, 1500), max_concurrent_scans=2)
        for _ in range(2):
            assert client.post("/api/scans").status_code == 202
        start = time.perf_counter()
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/scans").status_code == 200
        assert time.perf_counter() - start < 0.5

    def test_post_returns_before_scan_finishes(
        self, make_client: MakeClient, tmp_path: Path
    ) -> None:
        client = make_client(inventory_path=slow_inventory(tmp_path))
        start = time.perf_counter()
        scan = client.post("/api/scans").json()
        assert time.perf_counter() - start < 0.3
        assert client.get(f"/api/scans/{scan['id']}").json()["status"] == "RUNNING"


class TestInputLimits:
    def test_too_many_account_ids_is_422(self, client: TestClient) -> None:
        response = client.post("/api/scans", json={"account_ids": [str(i) for i in range(101)]})
        assert response.status_code == 422

    def test_overlong_account_id_is_422(self, client: TestClient) -> None:
        response = client.post("/api/scans", json={"account_ids": ["a" * 257]})
        assert response.status_code == 422

    def test_oversized_body_is_413(self, client: TestClient) -> None:
        body = json.dumps({"account_ids": ["a" * 200] * 90})  # ~18 KB > 16 KB limit
        response = client.post(
            "/api/scans", content=body, headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 413

    def test_oversized_chunked_body_is_413(self, client: TestClient) -> None:
        def chunks():
            for _ in range(40):
                yield b"x" * 1024

        response = client.post(
            "/api/scans", content=chunks(), headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 413

    def test_deeply_nested_snapshot_fails_scan_instead_of_500(
        self, make_client: MakeClient, tmp_path: Path
    ) -> None:
        path = tmp_path / "nested.json"
        path.write_text("[" * 100_000 + "]" * 100_000, encoding="utf-8")
        client = make_client(inventory_path=path)
        response = client.post("/api/scans")
        assert response.status_code == 202
        assert client.app.state.service.wait_until_idle(timeout=10)
        detail = client.get(f"/api/scans/{response.json()['id']}").json()
        assert detail["status"] == "FAILED"
        assert "RecursionError" not in (detail["error"] or "")


class TestHardening:
    def test_security_headers(self, client: TestClient) -> None:
        headers = client.get("/api/health").headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert headers["cache-control"] == "no-store"

    def test_docs_can_be_disabled(self, make_client: MakeClient) -> None:
        client = make_client(enable_docs=False)
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404

    def test_openapi_declares_the_api_key(self, client: TestClient) -> None:
        schemes = client.get("/openapi.json").json()["components"]["securitySchemes"]
        assert schemes["APIKeyHeader"] == {"type": "apiKey", "in": "header", "name": "X-API-Key"}

    def test_old_scans_are_pruned(self, make_client: MakeClient) -> None:
        client = make_client(max_scans_retained=2)
        ids = []
        for _ in range(4):
            response = client.post("/api/scans")
            assert response.status_code == 202
            assert client.app.state.service.wait_until_idle(timeout=10)
            ids.append(response.json()["id"])
        remaining = [s["id"] for s in client.get("/api/scans").json()]
        assert remaining == [ids[3], ids[2]]
        assert client.get(f"/api/scans/{ids[0]}/findings").status_code == 404

    def test_inventory_is_parsed_once_until_the_file_changes(
        self, make_client: MakeClient, tmp_path: Path
    ) -> None:
        client = make_client()
        service = client.app.state.service
        first = service.inventory()
        assert service.inventory() is first
        path = Path(service.settings.inventory_path)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["accounts"] = data["accounts"][:1]
        path.write_text(json.dumps(data), encoding="utf-8")
        assert service.inventory().account_ids == ["123456789012"]


def test_test_key_is_long_enough() -> None:
    assert len(TEST_API_KEY) >= MIN_KEY_LENGTH
