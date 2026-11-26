"""Modo Turso sem rede: o driver é trocado por um falso (sqlite3 que devolve tuplas).

Confere o adaptador (linhas por nome, commit/rollback, erros como sqlite3.Error) e que a
API inteira sobe e roda as migrações no modo Turso.
"""

import sqlite3
from pathlib import Path

import pytest
import turso_serverless
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core import banco as modulo_banco
from app.core.banco import ConexaoTurso, Linha, abrir_conexao
from app.core.config import settings
from app.main import criar_app

URL_FALSA = "libsql://banco-falso.turso.io"
TOKEN_FALSO = "token-falso"


@pytest.fixture
def chamadas_turso(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    chamadas: list[tuple[str, str]] = []
    arquivo = tmp_path / "turso_falso.db"

    def _connect(url: str, *, auth_token: str, **_: object) -> sqlite3.Connection:
        chamadas.append((url, auth_token))
        return sqlite3.connect(arquivo, check_same_thread=False)

    monkeypatch.setattr(modulo_banco.turso_serverless, "connect", _connect)
    monkeypatch.setattr(settings, "TURSO_DATABASE_URL", URL_FALSA)
    monkeypatch.setattr(settings, "TURSO_AUTH_TOKEN", SecretStr(TOKEN_FALSO))
    return chamadas


def test_testes_nunca_usam_o_turso_de_verdade() -> None:
    assert not settings.usa_turso


@pytest.mark.parametrize(
    ("url", "token"),
    [(None, None), ("", ""), (URL_FALSA, None), (URL_FALSA, ""), (None, TOKEN_FALSO)],
)
def test_turso_so_liga_com_as_duas_variaveis(
    monkeypatch: pytest.MonkeyPatch, url: str | None, token: str | None
) -> None:
    monkeypatch.setattr(settings, "TURSO_DATABASE_URL", url)
    monkeypatch.setattr(
        settings, "TURSO_AUTH_TOKEN", SecretStr(token) if token is not None else None
    )

    assert not settings.usa_turso


def test_abre_o_turso_com_url_e_token(chamadas_turso: list[tuple[str, str]]) -> None:
    conexao = abrir_conexao()
    try:
        assert isinstance(conexao, ConexaoTurso)
    finally:
        conexao.close()

    assert chamadas_turso == [(URL_FALSA, TOKEN_FALSO)]


def test_linhas_por_nome_e_transacao(chamadas_turso: list[tuple[str, str]]) -> None:
    conexao = abrir_conexao()
    try:
        conexao.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, Nome TEXT)")
        with conexao:
            cursor = conexao.execute("INSERT INTO t (Nome) VALUES (?)", ("Ana",))
        assert cursor.lastrowid == 1

        with pytest.raises(RuntimeError), conexao:
            conexao.execute("INSERT INTO t (Nome) VALUES (?)", ("Bia",))
            raise RuntimeError("falhou no meio")

        linhas = conexao.execute("SELECT id, Nome FROM t").fetchall()
    finally:
        conexao.close()

    assert len(linhas) == 1
    linha = linhas[0]
    assert isinstance(linha, Linha)
    assert linha["nome"] == linha["Nome"] == linha[1] == "Ana"
    assert dict(zip(linha.keys(), linha, strict=True)) == {"id": 1, "Nome": "Ana"}


@pytest.mark.parametrize(
    ("erro_driver", "erro_esperado"),
    [
        (turso_serverless.IntegrityError("x"), sqlite3.IntegrityError),
        (turso_serverless.ProgrammingError("x"), sqlite3.ProgrammingError),
        (turso_serverless.OperationalError("x"), sqlite3.OperationalError),
        (RuntimeError("rede caiu"), sqlite3.OperationalError),
    ],
)
def test_erros_do_driver_viram_sqlite3(
    erro_driver: Exception, erro_esperado: type[sqlite3.Error]
) -> None:
    class DriverQuebrado:
        def execute(self, *_: object) -> None:
            raise erro_driver

    with pytest.raises(erro_esperado):
        ConexaoTurso(DriverQuebrado()).execute("SELECT 1")


def test_api_sobe_e_migra_no_modo_turso(chamadas_turso: list[tuple[str, str]]) -> None:
    with TestClient(criar_app()) as http:
        resposta = http.get("/api/v1/health/db")

    assert resposta.status_code == 200
    assert resposta.json()["modo"] == "turso"
    assert len(chamadas_turso) >= 2  # subida (migrações) + a requisição
