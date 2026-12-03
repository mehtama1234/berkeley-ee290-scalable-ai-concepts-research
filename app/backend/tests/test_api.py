from fastapi.testclient import TestClient
import pytest

from app.backend.main import app
from app.backend.loaders import Repository


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as live:
        yield live


def test_health(client):
    health = client.get("/api/v1/health").json()
    assert health["sha256_integrity_ok"], health["integrity_errors"]
    assert [health[k] for k in ("papers_count","labs_count","mml_count")] == [13,8,8]


def test_damage_detected(tmp_path):
    repo = Repository.__new__(Repository)
    repo.root, repo.errors = tmp_path, []
    (tmp_path / "changed").write_bytes(b"modified")
    for name in ("changed", "missing"):
        repo.verify(name, "0"*64)
    assert repo.errors == ["changed", "missing"]


def test_atlas(client):
    url = "/api/v1/papers"
    first = client.get(url).json()["papers"][0]
    filters = dict(theme=first["theme_slug"], lens=first["lens"], limit=first["fundamental_limit"],
                   plane=first["product_plane"], q=first["title"].swapcase())
    result = client.get(url, params=filters).json()
    assert result == dict(total=1, filters_applied=filters, papers=[first])
    assert not client.get(url, params={"q":"no-such-citation"}).json()["papers"]


def test_boards(client):
    planes = client.get("/api/v1/vision/planes").json()
    assert [len(planes[k]) for k in ("planes","flywheels","horizons")] == [5,3,3]
    findings = client.get("/api/v1/findings/summary").json()
    assert len(findings["by_limit"]) == len(findings["contradictions"]) == 6


def test_studio(client):
    packets = client.get("/api/v1/mml").json()["packets"]
    kits = set()
    for p in packets:
        assert p["claims_allowed"] is False and p["review_status"] == "draft_awaiting_meaning_review"
        assert client.get("/api/v1/mml",params={"theme":p["slug"],"limit":p["fundamental_limit"]}).json()["packets"] == [p]
        detail = client.get("/api/v1/mml/"+p["slug"]).json()
        assert detail["revision_data"]["claims_allowed"] is False
        for name in [detail["deep_survey"], *detail["notebooklm"]]:
            assert client.get("/static-data/documents/"+name).is_success
        kits.update(detail["notebooklm"])
    assert len(kits)==24
    assert client.get("/api/v1/mml/missing").status_code==404


def test_simulation_contract(client):
    for lab in client.get("/api/v1/labs").json():
        url = f"/api/v1/labs/{lab}/simulate"
        assert client.post(url,json={"params":{}}).json()["series"]
        assert client.post(url,json={"params":{"unknown":1}}).status_code == 422
    assert client.post("/api/v1/labs/lab06/simulate",json={"params":{"kv_link_gbps":0}}).status_code == 422
    assert client.post("/api/v1/labs/missing/simulate",json={}).status_code==404


def test_cross_plane(client):
    url = "/api/v1/vision/flywheel-calc"
    base = client.post(url,json={}).json()
    assert base["lifecycle_cost_index"] == pytest.approx(1)
    for toggle,field in [("use_mla","kv_transfer_ms"),("use_disagg","p99_itl_ms"),
                         ("use_async","lifecycle_cost_index"),("use_harness","tokens_per_success")]:
        assert client.post(url,json={toggle:True}).json()[field] < base[field]
    assert client.post(url,json={"daily_requests":0}).status_code == 422
