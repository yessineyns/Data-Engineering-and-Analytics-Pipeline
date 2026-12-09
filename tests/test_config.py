from pipeline.config import get_db_settings


def test_db_url_is_built_from_environment(monkeypatch):
    monkeypatch.setenv("DB_HOST", "db.example")
    monkeypatch.setenv("DB_PORT", "6543")
    monkeypatch.setenv("DB_NAME", "warehouse")
    monkeypatch.setenv("DB_USER", "alice")
    monkeypatch.setenv("DB_PASSWORD", "secret")

    settings = get_db_settings()

    assert settings.url == "postgresql+psycopg://alice:secret@db.example:6543/warehouse"


def test_test_mode_uses_separate_database(monkeypatch):
    monkeypatch.setenv("DB_NAME", "warehouse")
    monkeypatch.setenv("TEST_DB_NAME", "warehouse_test")

    assert get_db_settings(test=True).name == "warehouse_test"
