import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.migracoes import MIGRACOES


def test_health_responde_ok(cliente: TestClient) -> None:
    resposta = cliente.get("/api/v1/health")

    assert resposta.status_code == 200
    assert resposta.json() == {"status": "ok"}


def test_health_db_responde_ok_depois_das_migracoes(cliente: TestClient) -> None:
    resposta = cliente.get("/api/v1/health/db")

    assert resposta.status_code == 200
    assert resposta.json() == {
        "status": "ok",
        "banco": "ok",
        "modo": "sqlite",
        "versao_schema": len(MIGRACOES),
    }


def test_health_db_da_503_se_faltar_tabela_de_negocio(
    cliente: TestClient, banco_temporario: Path
) -> None:
    con = sqlite3.connect(banco_temporario)
    try:
        con.execute("DROP TABLE notificacoes")
        con.commit()
    finally:
        con.close()

    resposta = cliente.get("/api/v1/health/db")

    assert resposta.status_code == 503
    assert resposta.json() == {
        "erro": {"codigo": "banco_incompleto", "mensagem": "O banco de dados está incompleto"}
    }


def test_health_db_da_503_sem_o_arquivo(
    cliente: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inexistente = tmp_path / "nao_existe.db"
    monkeypatch.setattr(settings, "SQLITE_PATH", inexistente)

    resposta = cliente.get("/api/v1/health/db")

    assert resposta.status_code == 503
    assert resposta.json() == {
        "erro": {"codigo": "banco_indisponivel", "mensagem": "O banco de dados não está disponível"}
    }
    # mode=rw: a checagem não pode criar um banco vazio no lugar.
    assert not inexistente.exists()


def test_health_db_da_503_sem_a_tabela_de_migracoes(
    cliente: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vazio = tmp_path / "vazio.db"
    sqlite3.connect(vazio).close()
    monkeypatch.setattr(settings, "SQLITE_PATH", vazio)

    resposta = cliente.get("/api/v1/health/db")

    assert resposta.status_code == 503
    assert resposta.json()["erro"]["codigo"] == "banco_indisponivel"


def test_documentacao_em_docs(cliente: TestClient) -> None:
    assert cliente.get("/docs").status_code == 200
    esquema = cliente.get("/api/v1/openapi.json").json()
    assert "/api/v1/health" in esquema["paths"]
    assert "/api/v1/health/db" in esquema["paths"]


def test_env_example_copiado_para_env_sobe(monkeypatch: pytest.MonkeyPatch) -> None:
    """Variáveis vazias do .env.example (COOKIE_SEGURO=, FRONTEND_DIST=) usam o padrão."""
    from app.core.config import RAIZ_REPOSITORIO, Settings

    for nome in ("COOKIE_SEGURO", "FRONTEND_DIST", "AMBIENTE"):
        monkeypatch.delenv(nome, raising=False)

    config = Settings(_env_file=RAIZ_REPOSITORIO / ".env.example")  # type: ignore[call-arg]

    assert config.COOKIE_SEGURO is None
    assert config.FRONTEND_DIST is None
    assert config.cookie_seguro is (config.AMBIENTE == "producao")
