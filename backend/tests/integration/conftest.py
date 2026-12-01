from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine

from alembic import command
from app.db import make_engine
from app.llm import service
from app.llm.settings import LLMSettings
from tests.test_migrations import _config


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    url = f"sqlite:///{tmp_path / 'integration.db'}"
    command.upgrade(_config(url), "head")
    engine = make_engine(url)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def without_provider_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = LLMSettings(_env_file=None, anthropic_api_key=None, openai_api_key=None)
    monkeypatch.setattr(service, "get_llm_settings", lambda: settings)
