import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.migracoes import (
    MIGRACOES,
    TABELAS_DE_NEGOCIO,
    ErroMigracao,
    Migracao,
    executar_migracoes,
    versao_atual,
)

V1 = Migracao(1, "cria tabela a", ("CREATE TABLE a (id INTEGER PRIMARY KEY, nome TEXT)",))
V2 = Migracao(2, "cria tabela b", ("CREATE TABLE b (id INTEGER PRIMARY KEY)",))


@pytest.fixture
def conexao(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    con = sqlite3.connect(tmp_path / "m.db")
    con.row_factory = sqlite3.Row
    yield con
    con.close()


def _tabelas(con: sqlite3.Connection) -> set[str]:
    linhas = con.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {linha["name"] for linha in linhas}


def test_lista_oficial_e_valida_e_cria_as_tabelas_de_negocio(conexao: sqlite3.Connection) -> None:
    executar_migracoes(conexao, MIGRACOES)

    assert _tabelas(conexao) == {"schema_migracoes", "sqlite_sequence"} | TABELAS_DE_NEGOCIO
    assert versao_atual(conexao) == len(MIGRACOES)


def test_aplica_em_ordem_e_registra_cada_versao(conexao: sqlite3.Connection) -> None:
    aplicadas = executar_migracoes(conexao, [V1, V2])

    assert aplicadas == [1, 2]
    assert {"a", "b"} <= _tabelas(conexao)
    linhas = conexao.execute("SELECT versao, nome, aplicada_em FROM schema_migracoes").fetchall()
    assert [(linha["versao"], linha["nome"]) for linha in linhas] == [
        (1, "cria tabela a"),
        (2, "cria tabela b"),
    ]
    assert all(linha["aplicada_em"].endswith("+00:00") for linha in linhas)


def test_rodar_de_novo_nao_aplica_nada(conexao: sqlite3.Connection) -> None:
    executar_migracoes(conexao, [V1])

    assert executar_migracoes(conexao, [V1]) == []
    assert executar_migracoes(conexao, [V1, V2]) == [2]
    assert versao_atual(conexao) == 2


def test_migracao_com_erro_nao_deixa_nada_pela_metade(conexao: sqlite3.Connection) -> None:
    quebrada = Migracao(
        2,
        "quebrada",
        ("CREATE TABLE c (id INTEGER PRIMARY KEY)", "ISTO NAO E SQL"),
    )

    with pytest.raises(sqlite3.Error):
        executar_migracoes(conexao, [V1, quebrada])

    assert versao_atual(conexao) == 1
    assert "c" not in _tabelas(conexao)


@pytest.mark.parametrize(
    "lista",
    [
        [V2],  # não começa em 1
        [V1, V1],  # repetida
        [V2, V1],  # fora de ordem
        [Migracao(1, "vazia", ())],  # sem comandos
    ],
)
def test_lista_invalida_e_recusada(conexao: sqlite3.Connection, lista: list[Migracao]) -> None:
    with pytest.raises(ErroMigracao):
        executar_migracoes(conexao, lista)


def test_banco_a_frente_do_codigo_e_recusado(conexao: sqlite3.Connection) -> None:
    executar_migracoes(conexao, [V1, V2])

    with pytest.raises(ErroMigracao, match="versão 2"):
        executar_migracoes(conexao, [V1])


def test_subida_da_api_cria_o_banco_e_a_tabela_de_controle(
    cliente: object, banco_temporario: Path
) -> None:
    assert banco_temporario.exists()
    con = sqlite3.connect(banco_temporario)
    con.row_factory = sqlite3.Row
    try:
        assert "schema_migracoes" in _tabelas(con)
    finally:
        con.close()
