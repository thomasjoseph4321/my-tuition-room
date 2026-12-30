from fastapi.testclient import TestClient
from tuition.main import app
from tuition import db, seed
from tuition.config import DATA_DIR


def test_startup_health_and_subjects():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db.migrate()
    seed.seed_fixtures()
    with TestClient(app) as client:
        _assert_health(client)


def _assert_health(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["ok"] is True
    subjects = client.get("/api/subjects").json()
    names = {s["name"] for s in subjects}
    assert "Mathematics" in names
    assert "Malayalam" in names
    profile = client.get("/api/profile").json()
    assert profile["board"] == "CBSE"
