from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.helpers import TEST_API_KEY, fast_copy_of_real_inventory


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[Callable[..., TestClient]]:
    """Build a TestClient over a temp DB and (by default) the real, latency-free inventory.

    The client sends a valid X-API-Key by default; pass ``authenticated=False``
    to get one without it. Any other keyword overrides a Settings field.
    """
    clients: list[TestClient] = []

    def factory(
        inventory_path: Path | None = None,
        database_name: str = "test.db",
        authenticated: bool = True,
        **overrides: Any,
    ) -> TestClient:
        fields: dict[str, Any] = {
            "inventory_path": str(inventory_path or fast_copy_of_real_inventory(tmp_path)),
            "database_url": f"sqlite:///{(tmp_path / database_name).as_posix()}",
            "max_workers": 4,
            "cors_origins": [],
            "api_key": TEST_API_KEY,
            "api_key_file": str(tmp_path / "unused_api_key"),
        }
        fields.update(overrides)
        headers = {"X-API-Key": TEST_API_KEY} if authenticated else {}
        client = TestClient(create_app(Settings(**fields)), headers=headers)
        client.__enter__()  # runs the lifespan (creates tables, recovers scans)
        clients.append(client)
        return client

    yield factory
    for c in clients:
        c.app.state.service.wait_until_idle()
        c.__exit__(None, None, None)


@pytest.fixture
def client(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client()
