"""Tabelas de negócio (seção 9 do docs/ARQUITETURA.md), montadas pelo executor oficial.

Confere a migração consolidada, os dados iniciais idempotentes, os CHECKs, os índices únicos
parciais da P2, os tipos (dinheiro em centavos, BOOLEAN, TIMESTAMPTZ, JSONB) e o locale do banco,
igual ao do Neon.
"""

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from app.core.banco import ORDEM_POR_NOME
from app.core.esquema import CONFIGURACOES_PADRAO, CONFIGURACOES_PIX, DADOS_INICIAIS
from app.core.migracoes import (
    MIGRACOES,
    TABELAS_DE_NEGOCIO,
    executar_migracoes,
    tabelas_faltando,
    versao_atual,
)
from tests.conftest import conectar_banco

AGORA = "2026-11-26T18:30:00+00:00"
STATUS_FINAIS = ("entregue", "cancelado", "nao_compareceu")

type Con = psycopg.Connection[DictRow]


@pytest.fixture
def conexao(banco_temporario: str) -> Iterator[Con]:
    """O banco da execução (migrado e zerado), com autocommit: cada INSERT vale sozinho."""
    with conectar_banco(banco_temporario, autocommit=True) as con:
        yield con


def _contar(con: Con, tabela: str) -> int:
    return int(con.execute(f"SELECT COUNT(*) AS n FROM {tabela}").fetchone()["n"])


def _inserir(con: Con, tabela: str, dados: dict[str, Any]) -> int:
    colunas = ", ".join(dados)
    marcadores = ", ".join("%s" for _ in dados)
    linha = con.execute(
        f"INSERT INTO {tabela} ({colunas}) VALUES ({marcadores}) RETURNING id",
        tuple(dados.values()),
    ).fetchone()
    return int(linha["id"])


def _usuario(con: Con, email: str = "ana@exemplo.com", **extra: Any) -> int:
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


def _operador(con: Con) -> int:
    return _usuario(con, "operador@exemplo.com", papel="operador", celular=None)


def _atendimento(con: Con, criado_por: int, **extra: Any) -> int:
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
        "cliente_novo": True,
        "chegada_em": AGORA,
        "criado_em": AGORA,
        "atualizado_em": AGORA,
    } | extra
    return _inserir(con, "atendimentos", dados)


def _agendamento(con: Con, criado_por: int, usuario_id: int | None, **extra: Any) -> int:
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


def _finalizar(con: Con, atendimento_id: int, status: str) -> None:
    colunas = {
        "entregue": "entregue_em = %(agora)s, forma_pagamento = 'pix', "
        "chegada_em = COALESCE(chegada_em, %(agora)s), "
        "cliente_novo = COALESCE(cliente_novo, FALSE)",
        "cancelado": "cancelado_em = %(agora)s",
        "nao_compareceu": "nao_compareceu_em = %(agora)s",
    }[status]
    con.execute(
        f"UPDATE atendimentos SET status = %(status)s, {colunas} WHERE id = %(id)s",
        {"status": status, "agora": AGORA, "id": atendimento_id},
    )


# --- migrações, dados iniciais e locale ----------------------------------------------------


def test_banco_vazio_recebe_todas_as_migracoes_em_ordem(banco_vazio: str) -> None:
    with conectar_banco(banco_vazio, autocommit=True) as con:
        aplicadas = executar_migracoes(con)
        linhas = con.execute("SELECT versao, nome FROM schema_migracoes ORDER BY versao").fetchall()
        faltando = tabelas_faltando(con)
        contagens = (_contar(con, "servicos"), _contar(con, "configuracoes"))

    assert aplicadas == [m.versao for m in MIGRACOES] == [1]
    assert [(linha["versao"], linha["nome"]) for linha in linhas] == [(1, "esquema inicial")]
    assert faltando == []
    assert contagens == (3, 14)


def test_rodar_de_novo_nao_reaplica_nem_duplica_os_dados_iniciais(conexao: Con) -> None:
    antes = (_contar(conexao, "servicos"), _contar(conexao, "configuracoes"))

    assert executar_migracoes(conexao) == []
    assert versao_atual(conexao) == len(MIGRACOES)
    assert _contar(conexao, "schema_migracoes") == len(MIGRACOES)
    assert (_contar(conexao, "servicos"), _contar(conexao, "configuracoes")) == antes == (3, 14)


def test_comandos_de_dados_iniciais_repetidos_nao_duplicam(conexao: Con) -> None:
    """Mesmo que um INSERT inicial rode de novo, nada duplica (ON CONFLICT DO NOTHING)."""
    assert len(DADOS_INICIAIS) == 2  # tipos de lavagem e configurações (com as do PIX)
    assert all("ON CONFLICT" in comando for comando in DADOS_INICIAIS)

    for comando in DADOS_INICIAIS:
        conexao.execute(comando)

    assert _contar(conexao, "servicos") == 3
    assert _contar(conexao, "configuracoes") == len(CONFIGURACOES_PADRAO) + len(CONFIGURACOES_PIX)


def test_configuracoes_padrao(conexao: Con) -> None:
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
        # início e conclusão ligados; a entrega (agradecimento) desligada
        "whatsapp_avisos": "iniciou,concluiu",
        # o PIX começa vazio, até o admin cadastrar
        "pix_chave": "",
        "pix_tipo": "",
        "pix_nome": "",
    }
    # TIMESTAMPTZ lido no formato de sempre: UTC, sem microssegundos.
    assert all(len(linha["atualizado_em"]) == 25 for linha in linhas)
    assert all(linha["atualizado_em"].endswith("+00:00") for linha in linhas)


def test_tipos_de_lavagem_de_exemplo(conexao: Con) -> None:
    linhas = conexao.execute(
        "SELECT nome, preco_centavos, duracao_min, ativo FROM servicos ORDER BY ordem"
    ).fetchall()

    assert [linha["nome"] for linha in linhas] == [
        "Lavagem simples",
        "Lavagem completa",
        "Lavagem completa com cera",
    ]
    assert all(isinstance(linha["preco_centavos"], int) for linha in linhas)
    assert all(linha["preco_centavos"] > 0 and linha["duracao_min"] > 0 for linha in linhas)
    assert all(linha["ativo"] is True for linha in linhas)


def test_banco_com_o_mesmo_locale_do_neon(conexao: Con) -> None:
    """Provedor builtin com C.UTF-8 (como o banco de produção) e as collations ICU usadas."""
    linha = conexao.execute(
        "SELECT datlocprovider, datcollate, datlocale, pg_encoding_to_char(encoding) AS cod "
        "FROM pg_database WHERE datname = current_database()"
    ).fetchone()
    assert (linha["datlocprovider"], linha["datcollate"], linha["datlocale"], linha["cod"]) == (
        "b",
        "C.UTF-8",
        "C.UTF-8",
        "UTF8",
    )
    collations = conexao.execute(
        "SELECT collname FROM pg_collation WHERE collname IN ('pt-BR-x-icu', 'und-x-icu')"
    ).fetchall()
    assert {c["collname"] for c in collations} == {"pt-BR-x-icu", "und-x-icu"}


def test_nomes_acentuados_em_ordem_alfabetica(conexao: Con) -> None:
    """A collation padrão (C.UTF-8) põe acentos e minúsculas no fim; a do app não."""
    for nome in ("Zé", "érica", "Bruno", "Álvaro"):
        _inserir(
            conexao,
            "servicos",
            {"nome": nome, "preco_centavos": 1, "criado_em": AGORA, "atualizado_em": AGORA},
        )
    sem_icu = conexao.execute("SELECT nome FROM servicos WHERE ordem = 0 ORDER BY nome").fetchall()
    com_icu = conexao.execute(
        f"SELECT nome FROM servicos WHERE ordem = 0 ORDER BY {ORDEM_POR_NOME}"
    ).fetchall()

    assert [n["nome"] for n in sem_icu] == ["Bruno", "Zé", "Álvaro", "érica"]
    assert [n["nome"] for n in com_icu] == ["Álvaro", "Bruno", "érica", "Zé"]


def test_sessao_em_utc_e_datas_lidas_em_utc(banco_temporario: str) -> None:
    """Mesmo com outra sessão em Recife, o texto lido é o UTC gravado."""
    with conectar_banco(banco_temporario, autocommit=True) as con:
        assert con.execute("SHOW TimeZone").fetchone()["TimeZone"] == "UTC"
        con.execute("SET TimeZone = 'America/Recife'")
        linha = con.execute(
            "SELECT %s::timestamptz AS em, %s::date AS dia",
            ("2027-03-10T09:00:00-03:00", "2027-03-10"),
        ).fetchone()
    assert (linha["em"], linha["dia"]) == ("2027-03-10T12:00:00+00:00", "2027-03-10")


# --- CHECKs ---------------------------------------------------------------------------------


@pytest.mark.parametrize("papel", ["gerente", "ADMIN", ""])
def test_papel_invalido_e_recusado(conexao: Con, papel: str) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        _usuario(conexao, papel=papel)


@pytest.mark.parametrize("celular", [None, "(81) 99999-9999", "+0819999999", "5581999999999"])
def test_cliente_sem_celular_e_celular_fora_do_e164_sao_recusados(
    conexao: Con, celular: str | None
) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        _usuario(conexao, celular=celular)


def test_email_e_unico(conexao: Con) -> None:
    _usuario(conexao)

    with pytest.raises(psycopg.errors.UniqueViolation) as erro:
        _usuario(conexao)
    assert erro.value.diag.constraint_name == "idx_usuarios_email"


@pytest.mark.parametrize("status", ["pronto", "AGUARDANDO", "lavando"])
def test_status_invalido_e_recusado(conexao: Con, status: str) -> None:
    operador = _operador(conexao)

    with pytest.raises(psycopg.errors.CheckViolation):
        _atendimento(conexao, operador, status=status)


@pytest.mark.parametrize("forma", ["cheque", "PIX", "boleto"])
def test_forma_de_pagamento_invalida_e_recusada(conexao: Con, forma: str) -> None:
    operador = _operador(conexao)

    with pytest.raises(psycopg.errors.CheckViolation):
        _atendimento(conexao, operador, status="entregue", entregue_em=AGORA, forma_pagamento=forma)


def test_origem_invalida_e_recusada(conexao: Con) -> None:
    operador = _operador(conexao)

    with pytest.raises(psycopg.errors.CheckViolation):
        _atendimento(conexao, operador, origem="agendamento")


@pytest.mark.parametrize("horario", ["9:00", "24:00", "09:60", "0900", "09:00:00"])
def test_horario_agendado_so_no_formato_hh_mm(conexao: Con, horario: str) -> None:
    operador = _operador(conexao)
    cliente = _usuario(conexao)

    with pytest.raises(psycopg.errors.CheckViolation):
        _agendamento(conexao, operador, cliente, horario_agendado=horario)
    assert _agendamento(conexao, operador, cliente, horario_agendado="23:30") > 0


@pytest.mark.parametrize(
    "faltando",
    [
        {"forma_pagamento": None},
        {"entregue_em": None},
        {"forma_pagamento": None, "entregue_em": None},
    ],
)
def test_entregue_exige_data_e_forma_de_pagamento(conexao: Con, faltando: dict[str, None]) -> None:
    operador = _operador(conexao)
    completo = {"status": "entregue", "entregue_em": AGORA, "forma_pagamento": "pix"}

    with pytest.raises(psycopg.errors.CheckViolation):
        _atendimento(conexao, operador, **(completo | faltando))

    assert _atendimento(conexao, operador, **completo) > 0


def test_mudar_para_entregue_sem_pagamento_e_recusado(conexao: Con) -> None:
    operador = _operador(conexao)
    atendimento = _atendimento(conexao, operador, status="concluido")

    with pytest.raises(psycopg.errors.CheckViolation):
        conexao.execute(
            "UPDATE atendimentos SET status = 'entregue', entregue_em = %s WHERE id = %s",
            (AGORA, atendimento),
        )


def test_na_fila_exige_check_in(conexao: Con) -> None:
    operador = _operador(conexao)

    with pytest.raises(psycopg.errors.CheckViolation):
        _atendimento(conexao, operador, chegada_em=None)


def test_agendamento_pelo_app_exige_conta_e_horario(conexao: Con) -> None:
    operador = _operador(conexao)
    cliente = _usuario(conexao)

    with pytest.raises(psycopg.errors.CheckViolation):
        _agendamento(conexao, operador, cliente, agendado_para=None)
    with pytest.raises(psycopg.errors.CheckViolation):
        _agendamento(conexao, operador, None)


# --- P2: índices únicos parciais ---------------------------------------------------------------


def test_placa_com_atendimento_ativo_e_recusada(conexao: Con) -> None:
    operador = _operador(conexao)
    _atendimento(conexao, operador, placa="XYZ9A87")

    with pytest.raises(psycopg.errors.UniqueViolation) as erro:
        _atendimento(conexao, operador, placa="XYZ9A87", nome_cliente="Outra pessoa")
    assert erro.value.diag.constraint_name == "idx_atend_placa_ativa"


@pytest.mark.parametrize("status_final", STATUS_FINAIS)
def test_placa_volta_a_ser_aceita_depois_do_final(conexao: Con, status_final: str) -> None:
    operador = _operador(conexao)
    anterior = _atendimento(conexao, operador, placa="XYZ9A87")
    _finalizar(conexao, anterior, status_final)

    assert _atendimento(conexao, operador, placa="XYZ9A87") > anterior


def test_conta_com_pedido_ativo_e_recusada(conexao: Con) -> None:
    operador = _operador(conexao)
    cliente = _usuario(conexao)
    _agendamento(conexao, operador, cliente, placa="AAA1A11")

    with pytest.raises(psycopg.errors.UniqueViolation) as erro:
        _agendamento(conexao, operador, cliente, placa="BBB2B22")
    assert erro.value.diag.constraint_name == "idx_atend_usuario_ativo"


@pytest.mark.parametrize("status_final", STATUS_FINAIS)
def test_conta_volta_a_ser_aceita_depois_do_final(conexao: Con, status_final: str) -> None:
    operador = _operador(conexao)
    cliente = _usuario(conexao)
    anterior = _agendamento(conexao, operador, cliente, placa="AAA1A11")
    _finalizar(conexao, anterior, status_final)

    assert _agendamento(conexao, operador, cliente, placa="BBB2B22") > anterior


def test_contas_diferentes_e_balcao_sem_conta_nao_se_bloqueiam(conexao: Con) -> None:
    operador = _operador(conexao)
    ana = _usuario(conexao)
    bia = _usuario(conexao, "bia@exemplo.com")

    _agendamento(conexao, operador, ana, placa="AAA1A11")
    _agendamento(conexao, operador, bia, placa="BBB2B22")
    _atendimento(conexao, operador, placa="CCC3C33")
    _atendimento(conexao, operador, placa="DDD4D44")

    assert _contar(conexao, "atendimentos") == 4


# --- tipos: dinheiro, booleanos e JSON --------------------------------------------------------


@pytest.mark.parametrize("valor", ["49,90", "R$ 49", "49.9"])
def test_preco_precisa_ser_inteiro_em_centavos(conexao: Con, valor: object) -> None:
    operador = _operador(conexao)
    servico = {"nome": "Teste", "criado_em": AGORA, "atualizado_em": AGORA}

    with pytest.raises(psycopg.errors.InvalidTextRepresentation):
        _inserir(conexao, "servicos", servico | {"preco_centavos": valor})
    with pytest.raises(psycopg.errors.InvalidTextRepresentation):
        _atendimento(conexao, operador, preco_centavos=valor)


def test_preco_negativo_e_recusado(conexao: Con) -> None:
    operador = _operador(conexao)

    with pytest.raises(psycopg.errors.CheckViolation):
        _atendimento(conexao, operador, preco_centavos=-1)


def test_colunas_de_dinheiro_sao_integer(conexao: Con) -> None:
    linhas = conexao.execute(
        "SELECT table_name, data_type FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND column_name = 'preco_centavos'"
    ).fetchall()
    assert {(linha["table_name"], linha["data_type"]) for linha in linhas} == {
        ("servicos", "integer"),
        ("atendimentos", "integer"),
    }


def test_booleano_nao_aceita_inteiro(conexao: Con) -> None:
    operador = _operador(conexao)

    with pytest.raises(psycopg.errors.DatatypeMismatch):
        _atendimento(conexao, operador, cliente_novo=1)


def test_detalhe_do_evento_e_jsonb(conexao: Con) -> None:
    operador = _operador(conexao)
    atendimento = _atendimento(conexao, operador)
    conexao.execute(
        "INSERT INTO atendimento_eventos (atendimento_id, tipo, em, detalhe) "
        "VALUES (%s, 'criado', %s, %s)",
        (atendimento, AGORA, Jsonb({"motivo": "automático", "posicao": 2})),
    )

    linha = conexao.execute(
        "SELECT detalhe, detalhe->>'motivo' AS motivo FROM atendimento_eventos"
    ).fetchone()
    assert linha["detalhe"] == {"motivo": "automático", "posicao": 2}
    assert linha["motivo"] == "automático"


# --- chaves estrangeiras e histórico de configurações ----------------------------------------


def test_chave_estrangeira_e_conferida(conexao: Con) -> None:
    operador = _operador(conexao)

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _atendimento(conexao, operador, servico_id=999)


def test_historico_de_configuracoes_aceita_chave_existente(conexao: Con) -> None:
    admin = _usuario(conexao, "admin@exemplo.com", papel="admin", celular=None)
    dados = {"valor_anterior": "2", "valor_novo": "3", "alterado_em": AGORA, "usuario_id": admin}

    assert _inserir(conexao, "configuracoes_historico", {"chave": "vagas"} | dados) > 0
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _inserir(conexao, "configuracoes_historico", {"chave": "nao_existe"} | dados)


def test_todas_as_tabelas_de_negocio_existem(conexao: Con) -> None:
    assert tabelas_faltando(conexao) == []
    assert len(TABELAS_DE_NEGOCIO) == 11
