from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient

from tests.helpers import fast_copy_of_real_inventory

ORDER_STATUS = {"FAIL": 0, "CANNOT_SCAN": 1, "PASS": 2}
ORDER_SEVERITY = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


def start(client: TestClient, body: dict | None = None) -> dict:
    response = (
        client.post("/api/scans", json=body) if body is not None else client.post("/api/scans")
    )
    assert response.status_code == 202, response.text
    # Scans run on the service's own pool; wait for it before reading results.
    assert client.app.state.service.wait_until_idle(timeout=10)
    return response.json()


def all_findings(client: TestClient, scan_id: str, **params: str) -> list[dict]:
    items: list[dict] = []
    page = 1
    while True:
        body = client.get(
            f"/api/scans/{scan_id}/findings", params={**params, "page": page, "page_size": 100}
        ).json()
        items.extend(body["items"])
        if len(items) >= body["total"]:
            return items
        page += 1


class TestBasics:
    def test_health(self, client: TestClient) -> None:
        response = client.get("/api/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

    def test_checks_catalog(self, client: TestClient) -> None:
        checks = client.get("/api/checks").json()
        assert len(checks) == 10
        ec2 = next(c for c in checks if c["id"] == "AWS-EC2-01")
        assert ec2 == {
            "id": "AWS-EC2-01",
            "title": "Security group doesn't expose SSH or RDP to the internet",
            "severity": "CRITICAL",
            "provider": "aws",
            "collection": "security_groups",
            "resource_id_field": "group_id",
        }


class TestStartingScans:
    def test_start_returns_running_then_completes(self, client: TestClient) -> None:
        scan = start(client)
        assert scan["status"] == "RUNNING"
        assert scan["finished_at"] is None
        assert len(scan["account_ids"]) == 4
        detail = client.get(f"/api/scans/{scan['id']}").json()
        assert detail["status"] == "COMPLETED"
        assert detail["started_at"].endswith("Z") and detail["finished_at"].endswith("Z")

    def test_start_with_selected_accounts(self, client: TestClient) -> None:
        scan = start(client, {"account_ids": ["example-corp-gcp"]})
        assert scan["account_ids"] == ["example-corp-gcp"]
        detail = client.get(f"/api/scans/{scan['id']}").json()
        assert [a["account_id"] for a in detail["accounts"]] == ["example-corp-gcp"]
        assert detail["counts_by_status"] == {"PASS": 7, "FAIL": 4, "CANNOT_SCAN": 0}

    def test_empty_body_object_scans_everything(self, client: TestClient) -> None:
        assert len(start(client, {})["account_ids"]) == 4

    def test_empty_account_list_is_422(self, client: TestClient) -> None:
        assert client.post("/api/scans", json={"account_ids": []}).status_code == 422

    def test_unknown_account_is_422(self, client: TestClient) -> None:
        response = client.post("/api/scans", json={"account_ids": ["123456789012", "nope"]})
        assert response.status_code == 422
        assert "nope" in response.json()["detail"]

    def test_wrong_type_is_422(self, client: TestClient) -> None:
        assert client.post("/api/scans", json={"account_ids": "123456789012"}).status_code == 422

    def test_unreadable_snapshot_marks_scan_failed(
        self, make_client: Callable[..., TestClient], tmp_path: Path
    ) -> None:
        client = make_client(inventory_path=tmp_path / "missing.json")
        scan = start(client)
        detail = client.get(f"/api/scans/{scan['id']}").json()
        assert detail["status"] == "FAILED"
        assert "could not be read" in detail["error"]
        # Internal paths stay in the server log, not in client-visible errors.
        assert "missing.json" not in detail["error"]
        assert str(tmp_path) not in detail["error"]
        assert detail["score"] is None


class TestReadingScans:
    def test_detail_counts_and_scores(self, client: TestClient) -> None:
        detail = client.get(f"/api/scans/{start(client)['id']}").json()
        assert detail["counts_by_status"] == {"PASS": 27, "FAIL": 18, "CANNOT_SCAN": 4}
        assert detail["fail_counts_by_severity"] == {
            "CRITICAL": 7,
            "HIGH": 8,
            "MEDIUM": 2,
            "LOW": 1,
        }
        assert detail["score"] == 60.0
        scores = {a["account_id"]: a["score"] for a in detail["accounts"]}
        assert scores["210987654321"] == 66.7

    def test_list_is_newest_first(self, client: TestClient) -> None:
        first, second = start(client), start(client)
        listed = client.get("/api/scans").json()
        assert [s["id"] for s in listed] == [second["id"], first["id"]]
        assert listed[0]["score"] == 60.0
        assert listed[0]["counts_by_status"]["FAIL"] == 18

    def test_unknown_scan_is_404(self, client: TestClient) -> None:
        assert client.get("/api/scans/does-not-exist").status_code == 404
        assert client.get("/api/scans/does-not-exist/findings").status_code == 404

    def test_scans_survive_restart(
        self, make_client: Callable[..., TestClient], tmp_path: Path
    ) -> None:
        inventory = fast_copy_of_real_inventory(tmp_path)
        scan_id = start(make_client(inventory))["id"]
        restarted = make_client(inventory)  # same database file, fresh app
        assert restarted.get(f"/api/scans/{scan_id}").json()["status"] == "COMPLETED"


class TestFindings:
    def test_finding_shape(self, client: TestClient) -> None:
        scan_id = start(client)["id"]
        item = client.get(f"/api/scans/{scan_id}/findings").json()["items"][0]
        assert set(item) == {
            "id",
            "scan_id",
            "check_id",
            "title",
            "provider",
            "account_id",
            "region",
            "resource_id",
            "status",
            "severity",
            "details",
        }
        assert item["scan_id"] == scan_id

    def test_default_pagination(self, client: TestClient) -> None:
        body = client.get(f"/api/scans/{start(client)['id']}/findings").json()
        assert body["total"] == 49
        assert body["page"] == 1 and body["page_size"] == 25
        assert len(body["items"]) == 25

    def test_last_page_and_beyond(self, client: TestClient) -> None:
        scan_id = start(client)["id"]
        page2 = client.get(f"/api/scans/{scan_id}/findings", params={"page": 2}).json()
        assert len(page2["items"]) == 24
        page9 = client.get(f"/api/scans/{scan_id}/findings", params={"page": 9}).json()
        assert page9["items"] == [] and page9["total"] == 49

    def test_pages_do_not_overlap(self, client: TestClient) -> None:
        scan_id = start(client)["id"]
        ids = [f["id"] for f in all_findings(client, scan_id)]
        assert len(ids) == len(set(ids)) == 49

    def test_invalid_pagination_is_422(self, client: TestClient) -> None:
        scan_id = start(client)["id"]
        for params in ({"page": 0}, {"page_size": 0}, {"page_size": 101}, {"page": "x"}):
            response = client.get(f"/api/scans/{scan_id}/findings", params=params)
            assert response.status_code == 422, params

    def test_order(self, client: TestClient) -> None:
        items = all_findings(client, start(client)["id"])
        keys = [
            (
                ORDER_STATUS[f["status"]],
                ORDER_SEVERITY[f["severity"]],
                f["check_id"],
                f["resource_id"] is not None,
                f["resource_id"] or "",
            )
            for f in items
        ]
        assert keys == sorted(keys)
        assert items[0]["status"] == "FAIL" and items[0]["severity"] == "CRITICAL"
        assert items[-1]["status"] == "PASS"

    def test_filters_are_case_insensitive(self, client: TestClient) -> None:
        scan_id = start(client)["id"]
        fails = client.get(f"/api/scans/{scan_id}/findings", params={"status": "fail"}).json()
        assert fails["total"] == 18
        assert {f["status"] for f in fails["items"]} == {"FAIL"}

        crit = client.get(
            f"/api/scans/{scan_id}/findings", params={"status": "Fail", "severity": "critical"}
        ).json()
        assert crit["total"] == 7

        gcp = client.get(f"/api/scans/{scan_id}/findings", params={"provider": "GCP"}).json()
        assert gcp["total"] == 11

        azure = client.get(
            f"/api/scans/{scan_id}/findings",
            params={"account_id": "8F14E45F-CEEA-4E7A-9D3B-2F6C1A0B7D21"},
        ).json()
        assert azure["total"] == 7

        iam = client.get(f"/api/scans/{scan_id}/findings", params={"check_id": "aws-iam-02"}).json()
        assert iam["total"] == 7  # 6 users in prod + 1 CANNOT_SCAN in dev

    def test_cannot_scan_for_errored_collection(self, client: TestClient) -> None:
        scan_id = start(client)["id"]
        items = client.get(
            f"/api/scans/{scan_id}/findings",
            params={"status": "cannot_scan", "account_id": "210987654321"},
        ).json()
        by_check = {f["check_id"]: f for f in items["items"]}
        assert by_check["AWS-IAM-01"]["resource_id"] is None
        assert "AccessDenied" in by_check["AWS-IAM-01"]["details"]
        assert "UnauthorizedOperation" in by_check["AWS-RDS-01"]["details"]
        assert by_check["AWS-EC2-01"]["resource_id"] == "sg-0b1c2d3e4f5a60002"

    def test_untrusted_text_is_returned_as_plain_data(self, client: TestClient) -> None:
        scan_id = start(client)["id"]
        response = client.get(f"/api/scans/{scan_id}/findings")
        assert response.headers["content-type"].startswith("application/json")

    def test_no_match_gives_empty_page(self, client: TestClient) -> None:
        scan_id = start(client)["id"]
        body = client.get(f"/api/scans/{scan_id}/findings", params={"provider": "oracle"}).json()
        assert body == {"items": [], "total": 0, "page": 1, "page_size": 25}
