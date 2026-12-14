from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config as config_module
from app.db.database import init_db
from app.main import create_app
from app.services import provider_config as provider_config_module


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    env_file = tmp_path / ".env"
    db_file = tmp_path / "test_bank.sqlite3"
    providers_file = tmp_path / "ai_providers.json"

    for key in (
        "OPENAI_API_KEY",
        "AI_BASE_URL",
        "AI_WIRE_API",
        "AI_MODEL",
        "AI_REASONING_EFFORT",
        "AI_STORE",
        "AI_ENABLE_FAILOVER",
        "ADMIN_TOKEN",
        "DATABASE_PATH",
        "AI_REQUEST_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)

    env_file.write_text(
        "\n".join(
            [
                "OPENAI_API_KEY=sk-test-primary-key",
                "AI_BASE_URL=https://primary.example.com/v1",
                "AI_WIRE_API=responses",
                "AI_MODEL=test-primary-model",
                "AI_REASONING_EFFORT=medium",
                "AI_STORE=false",
                "AI_ENABLE_FAILOVER=false",
                "ADMIN_TOKEN=change-me",
                f"DATABASE_PATH={db_file.as_posix()}",
                "AI_REQUEST_TIMEOUT_SECONDS=15",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(config_module, "ENV_PATH", env_file)
    monkeypatch.setattr(provider_config_module, "PROVIDERS_PATH", providers_file)
    config_module.reload_settings()
    assert Path(config_module.get_settings().database_path).resolve() == db_file.resolve()
    init_db(seed_subjects=True)

    yield {
        "env_file": env_file,
        "db_file": db_file,
        "providers_file": providers_file,
    }


@pytest.fixture()
def client(isolated_env) -> TestClient:
    app = create_app()
    return TestClient(app)
