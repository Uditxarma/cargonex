from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app


def test_health() -> None:
    r = TestClient(app).get("/api/v1/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_docs_off_unless_enabled() -> None:
    # Checks the code default, not the current env (dev compose turns docs on).
    assert Settings.model_fields["docs_enabled"].default is False
