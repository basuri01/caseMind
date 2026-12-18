from config import Settings


def test_empty_env_values_fall_back_to_defaults(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("STORAGE_DIR", "  ")
    monkeypatch.setenv("GEMINI_CONCURRENCY", "")
    monkeypatch.setenv("ORCHESTRATOR", "")
    s = Settings()
    assert s.database_url.startswith("sqlite:///") and s.database_url.endswith("casemind.db")
    assert s.storage_dir.name == "storage"
    assert s.gemini_concurrency == 1
    assert s.orchestrator == "python"


def test_mock_flag_parsing(monkeypatch):
    monkeypatch.setenv("MOCK_GEMINI", "TRUE")
    assert Settings().mock_gemini is True
    monkeypatch.setenv("MOCK_GEMINI", "false")
    assert Settings().mock_gemini is False
