from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app import database
from app.models import Setting
from app.services import settings_service


def test_migrations_match_models(db_url):
    with database.get_engine().connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), database.Base.metadata)
    assert diff == []


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_settings_defaults_and_update(client):
    body = client.get("/api/settings").json()
    assert body["search_provider"] == "brave"
    assert body["secrets"]["brave_api_key"]["configured"] is False
    assert body["database"]["dialect"] == "sqlite"

    res = client.put(
        "/api/settings",
        json={"min_score": 70, "excluded_domains": ["https://www.Example.com/jobs", "example.com"]},
    )
    assert res.status_code == 200
    assert res.json()["min_score"] == 70
    assert res.json()["excluded_domains"] == ["example.com"]
    assert client.put("/api/settings", json={"max_concurrency": 0}).status_code == 422


def test_secrets_are_encrypted_and_never_returned(client, db):
    secret = "brave-secret-key-123456"
    body = client.put("/api/settings", json={"brave_api_key": secret}).json()
    assert secret not in str(body)
    assert body["secrets"]["brave_api_key"] == {"configured": True, "hint": "****3456", "source": "database"}

    row = db.get(Setting, "brave_api_key")
    assert row.is_secret and secret not in row.value
    assert settings_service.load(db).provider_key("brave") == secret

    body = client.put("/api/settings", json={"brave_api_key": ""}).json()
    assert body["secrets"]["brave_api_key"]["configured"] is False
