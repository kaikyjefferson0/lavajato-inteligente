"""Configuração comum dos testes.

As variáveis abaixo são definidas ANTES de importar a aplicação, para que nenhum teste
leia o .env do desenvolvedor nem fale com o Turso de verdade.
"""

import os

os.environ["AMBIENTE"] = "teste"
os.environ["TURSO_DATABASE_URL"] = ""
os.environ["TURSO_AUTH_TOKEN"] = ""
os.environ["WHATSAPP_ATIVO"] = "false"
os.environ["ADMIN_EMAIL"] = ""
os.environ["ADMIN_SENHA"] = ""
os.environ["COOKIE_SEGURO"] = "false"

import sqlite3
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import criar_app
from app.modulos.usuarios.repositorio import criar_usuario

SENHA_PADRAO = "senha123"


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


@pytest.fixture
def novo_usuario(banco_temporario: Path) -> Callable[..., int]:
    """Cria um usuário direto no banco (o app já precisa ter subido). Devolve o id."""

    def _criar(
        papel: str = "cliente",
        email: str | None = None,
        senha: str = SENHA_PADRAO,
        nome: str = "Pessoa Teste",
    ) -> int:
        con = sqlite3.connect(banco_temporario)
        con.row_factory = sqlite3.Row
        try:
            with con:
                return criar_usuario(
                    con,
                    nome=nome,
                    email=email or f"{papel}@exemplo.com",
                    senha=senha,
                    papel=papel,
                    celular="+5581999999999" if papel == "cliente" else None,
                    agora=datetime.now(UTC),
                )
        finally:
            con.close()

    return _criar


def entrar(http: TestClient, email: str, senha: str = SENHA_PADRAO) -> dict[str, object]:
    resposta = http.post("/api/v1/sessoes", json={"email": email, "senha": senha})
    assert resposta.status_code == 201, resposta.text
    return resposta.json()
