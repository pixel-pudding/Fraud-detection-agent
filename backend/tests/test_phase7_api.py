"""Phase 7: the investigation endpoints the dashboard panels read."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from pvfic.api.app import app


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def _snapshot_ready(client: TestClient) -> bool:
    return client.get("/cases", params={"limit": 1}).status_code == 200


def test_health(client: TestClient) -> None:
    assert client.get("/health").status_code == 200


def test_cases_endpoint(client: TestClient) -> None:
    if not _snapshot_ready(client):
        pytest.skip("run `python -m pvfic gen` to populate data/snapshots")
    payload = client.get("/cases", params={"limit": 3}).json()
    assert payload["count"] <= 3
    assert all("subject_account_id" in case for case in payload["cases"])


def test_report_trace_and_ledger(client: TestClient) -> None:
    if not _snapshot_ready(client):
        pytest.skip("run `python -m pvfic gen` to populate data/snapshots")
    case_id = client.get("/cases", params={"limit": 1}).json()["cases"][0]["case_id"]
    report = client.post(f"/cases/{case_id}/investigate", json={"backend": "mock"}).json()
    assert report["violations"] == []
    assert report["report"]["findings"]

    trace = client.get(f"/cases/{case_id}/trace").json()
    assert trace["claims"]
    assert all("verdict" in row for row in trace["claims"])

    ledger = client.get(f"/cases/{case_id}/ledger").json()
    assert ledger["valid"] is True
