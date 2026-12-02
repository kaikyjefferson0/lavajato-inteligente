"""Tabelas de negócio (seção 9 do docs/ARQUITETURA.md), montadas pelo executor oficial.

Confere a ordem das migrações, os dados iniciais idempotentes, os CHECKs, os índices únicos
parciais da P2 e o dinheiro em centavos, no SQLite e pelo adaptador do Turso.
"""

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.core.banco import Conexao, ConexaoTurso
from app.core.esquema import CONFIGURACOES_PADRAO, CONFIGURACOES_PIX
from app.core.migracoes import (
    MIGRACOES,
    TABELAS_DE_NEGOCIO,
    executar_migracoes,
    tabelas_faltando,
    versao_atual,
)

AGORA = "2026-11-26T18:30:00+00:00"
STATUS_FINAIS = ("entregue", "cancelado", "nao_compareceu")


@pytest.fixture
def conexao(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    con = sqlite3.connect(tmp_path / "negocio.db")
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    executar_migracoes(con)
    yield con
    con.close()


def _contar(con: Conexao, tabela: str) -> int:
    return int(con.execute(f"SELECT COUNT(*) AS n FROM {tabela}").fetchone()["n"])


def _inserir(con: Conexao, tabela: str, dados: dict[str, Any]) -> int:
    colunas = ", ".join(dados)
    marcadores = ", ".join("?" for _ in dados)
    cursor = con.execute(
        f"INSERT INTO {tabela} ({colunas}) VALUES ({marcadores})", tuple(dados.values())
    )
    con.commit()
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def _usuario(con: Conexao, email: str = "ana@exemplo.com", **extra: Any) -> int:
    dados = {
        "nome": "Ana",
        "email": email,
        "celular": "+5581999999999",
        "senha_hash": "scrypt$hash",
        "papel": "cliente",
        "criado_em": AGORA,
        "atualizado_em": AGORA,
    } | extra
    return _inserir(con, "usuarios", dados)


def _operador(con: Conexao) -> int:
    return _usuario(con, "operador@exemplo.com", papel="operador", celular=None)


def _atendimento(con: Conexao, criado_por: int, **extra: Any) -> int:
    """Atendimento de balcão aguardando na fila; `extra` troca qualquer coluna."""
    dados = {
        "origem": "balcao",
        "usuario_id": None,
        "criado_por_id": criado_por,
        "nome_cliente": "Bia",
        "placa": "ABC1D23",
        "modelo": "Onix",
        "servico_id": 1,
        "servico_nome": "Lavagem simples",
        "preco_centavos": 3000,
        "duracao_min": 30,
        "data_agendada": "2026-11-26",
        "status": "aguardando",
        "cliente_novo": 1,
        "chegada_em": AGORA,
        "criado_em": AGORA,
        "atualizado_em": AGORA,
    } | extra
    return _inserir(con, "atendimentos", dados)


def _agendamento(con: Conexao, criado_por: int, usuario_id: int | None, **extra: Any) -> int:
    dados = {
        "origem": "app",
        "usuario_id": usuario_id,
        "agendado_para": "2026-11-27T12:00:00+00:00",
        "horario_agendado": "09:00",
        "data_agendada": "2026-11-27",
        "status": "agendado",
        "cliente_novo": None,
        "chegada_em": None,
    } | extra
    return _atendimento(con, criado_por, **dados)


def _finalizar(con: Conexao, atendimento_id: int, status: str) -> None:
    colunas = {
        "entregue": "entregue_em = :agora, forma_pagamento = 'pix', "
        "chegada_em = COALESCE(chegada_em, :agora), cliente_novo = COALESCE(cliente_novo, 0)",
        "cancelado": "cancelado_em = :agora",
        "nao_compareceu": "nao_compareceu_em = :agora",
    }[status]
    con.execute(
        f"UPDATE atendimentos SET status = :status, {colunas} WHERE id = :id",
        {"status": status, "agora": AGORA, "id": atendimento_id},
    )
    con.commit()


# --- migrações e dados iniciais ------------------------------------------------------------


def test_banco_vazio_recebe_todas_as_migracoes_em_ordem(tmp_path: Path) -> None:
    con = sqlite3.connect(tmp_path / "vazio.db")
    con.row_factory = sqlite3.Row
    try:
        aplicadas = executar_migracoes(con)
        linhas = con.execute("SELECT versao, nome FROM schema_migracoes ORDER BY versao").fetchall()
        faltando = tabelas_faltando(con)
    finally:
        con.close()

    assert aplicadas == [m.versao for m in MIGRACOES]
    assert [(linha["versao"], linha["nome"]) for linha in linhas] == [
        (m.versao, m.nome) for m in MIGRACOES
    ]
    assert faltando == []


def test_rodar_de_novo_nao_reaplica_nem_duplica_os_dados_iniciais(
    conexao: sqlite3.Connection,
) -> None:
    antes = (_contar(conexao, "servicos"), _contar(conexao, "configuracoes"))

    assert executar_migracoes(conexao) == []
    assert versao_atual(conexao) == len(MIGRACOES)
    assert _contar(conexao, "schema_migracoes") == len(MIGRACOES)
    assert (_contar(conexao, "servicos"), _contar(conexao, "configuracoes")) == antes == (3, 14)


def test_comandos_de_dados_iniciais_repetidos_nao_duplicam(conexao: sqlite3.Connection) -> None:
    """Mesmo que um INSERT inicial rode de novo, nada duplica (INSERT OR IGNORE)."""
    sementes = [c for m in MIGRACOES for c in m.comandos if "INSERT OR IGNORE" in c]
    assert len(sementes) == 3  # tipos de lavagem, configurações (v4) e chaves do PIX (v9)

    for comando in sementes:
        conexao.execute(comando)
    conexao.commit()

    assert _contar(conexao, "servicos") == 3
    assert _contar(conexao, "configuracoes") == len(CONFIGURACOES_PADRAO) + len(CONFIGURACOES_PIX)


def test_configuracoes_padrao(conexao: sqlite3.Connection) -> None:
    linhas = conexao.execute("SELECT chave, valor, atualizado_em FROM configuracoes").fetchall()

    assert {linha["chave"]: linha["valor"] for linha in linhas} == {
        "prioridade_n": "2",
        "vagas": "2",
        "previsao_ativa": "0",
        "tolerancia_min": "15",
        "abertura": "08:00",
        "fechamento": "18:00",
        "intervalo_min": "30",
        "dias_semana": "1,2,3,4,5,6",
        "antecedencia_min": "30",
        "horizonte_dias": "30",
        # v10: início e conclusão ligados; a entrega (agradecimento) desligada
        "whatsapp_avisos": "iniciou,concluiu",
        # v9: o PIX começa vazio, até o admin cadastrar
        "pix_chave": "",
        "pix_tipo": "",
        "pix_nome": "",
    }
    assert all(linha["atualizado_em"].endswith("+00:00") for linha in linhas)


def test_tipos_de_lavagem_de_exemplo(conexao: sqlite3.Connection) -> None:
    linhas = conexao.execute(
        "SELECT nome, preco_centavos, typeof(preco_centavos) AS tipo, duracao_min, ativo "
        "FROM servicos ORDER BY ordem"
    ).fetchall()

    assert len(linhas) == 3
    assert all(linha["tipo"] == "integer" for linha in linhas)
    assert all(linha["preco_centavos"] > 0 and linha["duracao_min"] > 0 for linha in linhas)
    assert all(linha["ativo"] == 1 for linha in linhas)


# --- CHECKs ---------------------------------------------------------------------------------


@pytest.mark.parametrize("papel", ["gerente", "ADMIN", ""])
def test_papel_invalido_e_recusado(conexao: sqlite3.Connection, papel: str) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _usuario(conexao, papel=papel)


def test_cliente_sem_celular_e_celular_fora_do_e164_sao_recusados(
    conexao: sqlite3.Connection,
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _usuario(conexao, celular=None)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _usuario(conexao, celular="(81) 99999-9999")


def test_email_e_unico(conexao: sqlite3.Connection) -> None:
    _usuario(conexao)

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        _usuario(conexao)


@pytest.mark.parametrize("status", ["pronto", "AGUARDANDO", "lavando"])
def test_status_invalido_e_recusado(conexao: sqlite3.Connection, status: str) -> None:
    operador = _operador(conexao)

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _atendimento(conexao, operador, status=status)


@pytest.mark.parametrize("forma", ["cheque", "PIX", "boleto"])
def test_forma_de_pagamento_invalida_e_recusada(conexao: sqlite3.Connection, forma: str) -> None:
    operador = _operador(conexao)

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _atendimento(conexao, operador, status="entregue", entregue_em=AGORA, forma_pagamento=forma)


def test_origem_invalida_e_recusada(conexao: sqlite3.Connection) -> None:
    operador = _operador(conexao)

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _atendimento(conexao, operador, origem="agendamento")


@pytest.mark.parametrize(
    "faltando",
    [
        {"forma_pagamento": None},
        {"entregue_em": None},
        {"forma_pagamento": None, "entregue_em": None},
    ],
)
def test_entregue_exige_data_e_forma_de_pagamento(
    conexao: sqlite3.Connection, faltando: dict[str, None]
) -> None:
    operador = _operador(conexao)
    completo = {"status": "entregue", "entregue_em": AGORA, "forma_pagamento": "pix"}

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _atendimento(conexao, operador, **(completo | faltando))

    assert _atendimento(conexao, operador, **completo) > 0


def test_mudar_para_entregue_sem_pagamento_e_recusado(conexao: sqlite3.Connection) -> None:
    operador = _operador(conexao)
    atendimento = _atendimento(conexao, operador, status="concluido")

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conexao.execute(
            "UPDATE atendimentos SET status = 'entregue', entregue_em = ? WHERE id = ?",
            (AGORA, atendimento),
        )


def test_na_fila_exige_check_in(conexao: sqlite3.Connection) -> None:
    operador = _operador(conexao)

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _atendimento(conexao, operador, chegada_em=None)


def test_agendamento_pelo_app_exige_conta_e_horario(conexao: sqlite3.Connection) -> None:
    operador = _operador(conexao)
    cliente = _usuario(conexao)

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _agendamento(conexao, operador, cliente, agendado_para=None)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _agendamento(conexao, operador, None)


# --- P2: índices únicos parciais ---------------------------------------------------------------


def test_placa_com_atendimento_ativo_e_recusada(conexao: sqlite3.Connection) -> None:
    operador = _operador(conexao)
    _atendimento(conexao, operador, placa="XYZ9A87")

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        _atendimento(conexao, operador, placa="XYZ9A87", nome_cliente="Outra pessoa")


@pytest.mark.parametrize("status_final", STATUS_FINAIS)
def test_placa_volta_a_ser_aceita_depois_do_final(
    conexao: sqlite3.Connection, status_final: str
) -> None:
    operador = _operador(conexao)
    anterior = _atendimento(conexao, operador, placa="XYZ9A87")
    _finalizar(conexao, anterior, status_final)

    assert _atendimento(conexao, operador, placa="XYZ9A87") > anterior


def test_conta_com_pedido_ativo_e_recusada(conexao: sqlite3.Connection) -> None:
    operador = _operador(conexao)
    cliente = _usuario(conexao)
    _agendamento(conexao, operador, cliente, placa="AAA1A11")

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        _agendamento(conexao, operador, cliente, placa="BBB2B22")


@pytest.mark.parametrize("status_final", STATUS_FINAIS)
def test_conta_volta_a_ser_aceita_depois_do_final(
    conexao: sqlite3.Connection, status_final: str
) -> None:
    operador = _operador(conexao)
    cliente = _usuario(conexao)
    anterior = _agendamento(conexao, operador, cliente, placa="AAA1A11")
    _finalizar(conexao, anterior, status_final)

    assert _agendamento(conexao, operador, cliente, placa="BBB2B22") > anterior


def test_contas_diferentes_e_balcao_sem_conta_nao_se_bloqueiam(
    conexao: sqlite3.Connection,
) -> None:
    operador = _operador(conexao)
    ana = _usuario(conexao)
    bia = _usuario(conexao, "bia@exemplo.com")

    _agendamento(conexao, operador, ana, placa="AAA1A11")
    _agendamento(conexao, operador, bia, placa="BBB2B22")
    _atendimento(conexao, operador, placa="CCC3C33")
    _atendimento(conexao, operador, placa="DDD4D44")

    assert _contar(conexao, "atendimentos") == 4


# --- dinheiro em centavos ---------------------------------------------------------------------


@pytest.mark.parametrize("valor", [49.9, "49,90", "R$ 49"])
def test_preco_precisa_ser_inteiro_em_centavos(conexao: sqlite3.Connection, valor: object) -> None:
    operador = _operador(conexao)
    servico = {"nome": "Teste", "criado_em": AGORA, "atualizado_em": AGORA}

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _inserir(conexao, "servicos", servico | {"preco_centavos": valor})
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _atendimento(conexao, operador, preco_centavos=valor)


def test_preco_inteiro_e_guardado_como_integer(conexao: sqlite3.Connection) -> None:
    operador = _operador(conexao)
    atendimento = _atendimento(conexao, operador, preco_centavos=4990)

    linha = conexao.execute(
        "SELECT preco_centavos, typeof(preco_centavos) AS tipo FROM atendimentos WHERE id = ?",
        (atendimento,),
    ).fetchone()
    assert (linha["preco_centavos"], linha["tipo"]) == (4990, "integer")


# --- chaves estrangeiras e histórico de configurações ----------------------------------------


def test_chave_estrangeira_e_conferida(conexao: sqlite3.Connection) -> None:
    operador = _operador(conexao)

    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        _atendimento(conexao, operador, servico_id=999)


def test_historico_de_configuracoes_aceita_chave_existente(conexao: sqlite3.Connection) -> None:
    admin = _usuario(conexao, "admin@exemplo.com", papel="admin", celular=None)
    dados = {"valor_anterior": "2", "valor_novo": "3", "alterado_em": AGORA, "usuario_id": admin}

    assert _inserir(conexao, "configuracoes_historico", {"chave": "vagas"} | dados) > 0
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        _inserir(conexao, "configuracoes_historico", {"chave": "nao_existe"} | dados)


# --- adaptador do Turso -----------------------------------------------------------------------


def test_migracoes_pelo_adaptador_do_turso(tmp_path: Path) -> None:
    """Mesmo executor pelo ConexaoTurso, com o driver falso (sqlite3 que devolve tuplas)."""
    arquivo = tmp_path / "turso_falso.db"
    conexao = ConexaoTurso(sqlite3.connect(arquivo, check_same_thread=False))
    try:
        conexao.execute("PRAGMA foreign_keys = ON")
        assert executar_migracoes(conexao) == [m.versao for m in MIGRACOES]
        assert executar_migracoes(conexao) == []
        assert versao_atual(conexao) == len(MIGRACOES)
        assert tabelas_faltando(conexao) == []
        assert _contar(conexao, "servicos") == 3
        assert _contar(conexao, "configuracoes") == len(CONFIGURACOES_PADRAO) + len(
            CONFIGURACOES_PIX
        )

        operador = _operador(conexao)
        _atendimento(conexao, operador, placa="TUR5O00")
        with pytest.raises(sqlite3.IntegrityError):
            _atendimento(conexao, operador, placa="TUR5O00")
        conexao.rollback()
        with pytest.raises(sqlite3.IntegrityError):
            _atendimento(conexao, operador, status="entregue", entregue_em=AGORA)
    finally:
        conexao.close()

    con = sqlite3.connect(arquivo)
    try:
        tabelas = {n for (n,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()
    assert tabelas >= TABELAS_DE_NEGOCIO
