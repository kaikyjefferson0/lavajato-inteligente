"""Configuração comum dos testes.

As variáveis abaixo são definidas ANTES de importar a aplicação, para que nenhum teste
leia o .env do desenvolvedor nem fale com o Turso de verdade.
"""

import os

os.environ["AMBIENTE"] = "teste"
os.environ["TURSO_DATABASE_URL"] = ""
os.environ["TURSO_AUTH_TOKEN"] = ""
os.environ["WHATSAPP_ATIVO"] = "false"

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import criar_app


@pytest.fixture(autouse=True)
def banco_temporario(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Cada teste usa o seu próprio arquivo SQLite, criado pelas migrações na subida."""
    caminho = tmp_path / "teste.db"
    monkeypatch.setattr(settings, "SQLITE_PATH", caminho)
    monkeypatch.setattr(settings, "FRONTEND_DIST", tmp_path / "sem-front")
    return caminho


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    """Cliente HTTP com o lifespan rodando (migrações aplicadas)."""
    with TestClient(criar_app()) as http:
        yield http
