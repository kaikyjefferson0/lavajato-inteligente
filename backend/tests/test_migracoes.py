import threading
from collections.abc import Iterator

import psycopg
import pytest
from psycopg.rows import DictRow

from app.core.migracoes import (
    MIGRACOES,
    TABELAS_DE_NEGOCIO,
    ErroMigracao,
    Migracao,
    executar_migracoes,
    tabelas_faltando,
    versao_atual,
)
from tests.conftest import conectar_banco

V1 = Migracao(1, "cria tabela a", ("CREATE TABLE a (id INTEGER PRIMARY KEY, nome TEXT)",))
V2 = Migracao(2, "cria tabela b", ("CREATE TABLE b (id INTEGER PRIMARY KEY)",))


@pytest.fixture
def conexao(banco_vazio: str) -> Iterator[psycopg.Connection[DictRow]]:
    """Banco vazio, com autocommit (como as conexões do app)."""
    with conectar_banco(banco_vazio, autocommit=True) as con:
        yield con


def _tabelas(con: psycopg.Connection[DictRow]) -> set[str]:
    linhas = con.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()"
    ).fetchall()
    return {linha["table_name"] for linha in linhas}


def test_lista_oficial_e_valida_e_cria_as_tabelas_de_negocio(
    conexao: psycopg.Connection[DictRow],
) -> None:
    assert versao_atual(conexao) == 0
    assert tabelas_faltando(conexao) == sorted(TABELAS_DE_NEGOCIO)

    executar_migracoes(conexao, MIGRACOES)

    assert _tabelas(conexao) == {"schema_migracoes"} | TABELAS_DE_NEGOCIO
    assert versao_atual(conexao) == len(MIGRACOES)
    assert tabelas_faltando(conexao) == []


def test_aplica_em_ordem_e_registra_cada_versao(conexao: psycopg.Connection[DictRow]) -> None:
    aplicadas = executar_migracoes(conexao, [V1, V2])

    assert aplicadas == [1, 2]
    assert {"a", "b"} <= _tabelas(conexao)
    linhas = conexao.execute(
        "SELECT versao, nome, aplicada_em FROM schema_migracoes ORDER BY versao"
    ).fetchall()
    assert [(linha["versao"], linha["nome"]) for linha in linhas] == [
        (1, "cria tabela a"),
        (2, "cria tabela b"),
    ]
    assert all(linha["aplicada_em"].endswith("+00:00") for linha in linhas)


def test_rodar_de_novo_nao_aplica_nada(conexao: psycopg.Connection[DictRow]) -> None:
    executar_migracoes(conexao, [V1])

    assert executar_migracoes(conexao, [V1]) == []
    assert executar_migracoes(conexao, [V1, V2]) == [2]
    assert versao_atual(conexao) == 2


def test_migracao_com_erro_nao_deixa_nada_pela_metade(conexao: psycopg.Connection[DictRow]) -> None:
    """O Postgres desfaz o DDL junto: a tabela criada antes do erro também some."""
    quebrada = Migracao(
        2,
        "quebrada",
        ("CREATE TABLE c (id INTEGER PRIMARY KEY)", "ISTO NAO E SQL"),
    )

    with pytest.raises(psycopg.errors.SyntaxError):
        executar_migracoes(conexao, [V1, quebrada])

    assert versao_atual(conexao) == 1
    assert "c" not in _tabelas(conexao)
    # A trava das migrações foi solta: a próxima subida migra normalmente.
    assert executar_migracoes(conexao, [V1, V2]) == [2]


@pytest.mark.parametrize(
    "lista",
    [
        [V2],  # não começa em 1
        [V1, V1],  # repetida
        [V2, V1],  # fora de ordem
        [Migracao(1, "vazia", ())],  # sem comandos
    ],
)
def test_lista_invalida_e_recusada(
    conexao: psycopg.Connection[DictRow], lista: list[Migracao]
) -> None:
    with pytest.raises(ErroMigracao):
        executar_migracoes(conexao, lista)


def test_banco_a_frente_do_codigo_e_recusado(conexao: psycopg.Connection[DictRow]) -> None:
    executar_migracoes(conexao, [V1, V2])

    with pytest.raises(ErroMigracao, match="versão 2"):
        executar_migracoes(conexao, [V1])


def test_duas_instancias_ao_mesmo_tempo_migram_uma_vez_so(banco_vazio: str) -> None:
    """Deploy com duas instâncias: o advisory lock faz a segunda esperar e não reaplicar nada."""
    lenta = Migracao(1, "lenta", ("SELECT pg_sleep(0.5)", "CREATE TABLE a (id INTEGER)"))
    resultados: list[list[int]] = []
    erros: list[BaseException] = []

    def migrar() -> None:
        try:
            with conectar_banco(banco_vazio, autocommit=True) as con:
                resultados.append(executar_migracoes(con, [lenta]))
        except BaseException as erro:
            erros.append(erro)

    threads = [threading.Thread(target=migrar) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert erros == []
    assert sorted(resultados) == [[], [1]]


def test_subida_da_api_deixa_o_banco_migrado(cliente: object, banco_temporario: str) -> None:
    with conectar_banco(banco_temporario, autocommit=True) as con:
        assert "schema_migracoes" in _tabelas(con)
        assert versao_atual(con) == len(MIGRACOES)
