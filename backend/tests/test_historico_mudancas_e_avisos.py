"""GET /historico/configuracoes e GET /historico/notificacoes (seção 10.4), só para o admin.

Relógio fixo: quarta, 10/03/2027, 09:00 em Recife (12:00 UTC). As mudanças passam pelo PATCH real
(que grava o histórico); os avisos são gravados direto no banco, com o instante de cada um.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from itertools import count
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import RECIFE, Relogio, conectar_banco, entrar

API = "/api/v1"
_PLACAS = count(1)


@pytest.fixture
def pessoas(
    cliente: TestClient, novo_usuario: Callable[..., int], relogio: Relogio
) -> dict[str, int]:
    return {
        "operador": novo_usuario("operador", email="operador@exemplo.com", nome="Bia Operadora"),
        "admin": novo_usuario("admin", email="admin@exemplo.com", nome="Dona Admin"),
    }


def como(http: TestClient, quem: str) -> TestClient:
    entrar(http, f"{quem}@exemplo.com")
    return http


def utc(local: str) -> str:
    return datetime.fromisoformat(local).replace(tzinfo=RECIFE).astimezone(UTC).isoformat()


def pedir(http: TestClient, rota: str, **params: Any) -> dict[str, Any]:
    resposta = como(http, "admin").get(f"{API}/historico/{rota}", params=params)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


# --- Mudanças de configuração -------------------------------------------------------------


def test_mudancas_de_configuracao_e_de_tempo_na_mesma_lista(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    admin = como(cliente, "admin")
    relogio.ir_para("2027-03-09 10:00")
    assert admin.patch(f"{API}/configuracoes", json={"vagas": 3}).status_code == 200
    relogio.ir_para("2027-03-10 08:00")
    mudou = admin.patch(f"{API}/configuracoes", json={"prioridade_n": 4, "duracoes": {"2": 70}})
    assert mudou.status_code == 200, mudou.text
    relogio.ir_para("2027-03-10 09:00")

    corpo = pedir(cliente, "configuracoes", de="2027-03-09", ate="2027-03-10")

    assert corpo["total"] == 3
    resumo = [
        (m["origem"], m["chave"], m["valor_anterior"], m["valor_novo"], m["usuario"]["nome"])
        for m in corpo["itens"]
    ]
    assert resumo == [
        ("configuracao", "prioridade_n", "2", "4", "Dona Admin"),
        ("servico", "duracao_min", "60", "70", "Dona Admin"),
        ("configuracao", "vagas", "2", "3", "Dona Admin"),
    ]
    assert corpo["itens"][1]["servico_nome"] == "Lavagem completa"
    assert corpo["itens"][1]["id"].startswith("s")
    assert corpo["itens"][0]["id"].startswith("c")
    # Sem período: só hoje.
    assert pedir(cliente, "configuracoes")["total"] == 2


def test_mudanca_feita_pelo_sistema_vem_sem_usuario_e_com_o_motivo(
    cliente: TestClient, pessoas: dict[str, int], banco_temporario: str
) -> None:
    con = conectar_banco(banco_temporario)
    try:
        with con:
            con.execute(
                "INSERT INTO configuracoes_historico "
                "(chave, valor_anterior, valor_novo, alterado_em, usuario_id, motivo) "
                "VALUES ('previsao_ativa', '1', '0', %s, NULL, 'desligada automaticamente')",
                (utc("2027-03-10 08:30"),),
            )
    finally:
        con.close()

    [mudanca] = pedir(cliente, "configuracoes")["itens"]

    assert mudanca["usuario"] is None
    assert mudanca["motivo"] == "desligada automaticamente"


def test_mudancas_paginadas(cliente: TestClient, pessoas: dict[str, int], relogio: Relogio) -> None:
    admin = como(cliente, "admin")
    for vagas in (3, 4, 5):
        relogio.avancar(1)
        assert admin.patch(f"{API}/configuracoes", json={"vagas": vagas}).status_code == 200

    pagina = pedir(cliente, "configuracoes", por_pagina=2, pagina=2)

    assert pagina["total"] == 3
    assert [m["valor_novo"] for m in pagina["itens"]] == ["3"]


# --- Avisos do WhatsApp ---------------------------------------------------------------------


@pytest.fixture
def avisos(banco_temporario: str, pessoas: dict[str, int]) -> Callable[..., int]:
    """Grava um atendimento de balcão e um aviso dele, criado em `quando` (Recife)."""

    def _gravar(
        *, quando: str, status: str = "registrada", tipo: str = "iniciou", erro: str | None = None
    ) -> int:
        con = conectar_banco(banco_temporario)
        try:
            with con:
                atendimento = con.execute(
                    "INSERT INTO atendimentos (origem, criado_por_id, nome_cliente, celular, "
                    "placa, modelo, servico_id, servico_nome, preco_centavos, data_agendada, "
                    "status, cliente_novo, chegada_em, criado_em, atualizado_em) "
                    "VALUES ('balcao', %s, 'Ana Souza', '+5581900000042', %s, 'Uno', 1, "
                    "'Lavagem simples', 3000, %s, 'cancelado', TRUE, %s, %s, %s) RETURNING id",
                    (
                        pessoas["operador"],
                        f"AVI{next(_PLACAS):04d}",
                        quando[:10],
                        utc(quando),
                        utc(quando),
                        utc(quando),
                    ),
                ).fetchone()
                aviso = con.execute(
                    "INSERT INTO notificacoes (atendimento_id, tipo, telefone, template, status, "
                    "erro, tentativas, criado_em, atualizado_em) "
                    "VALUES (%s, %s, '5581900000042', 'lavagem_iniciada', %s, %s, 1, %s, %s) "
                    "RETURNING id",
                    (atendimento["id"], tipo, status, erro, utc(quando), utc(quando)),
                ).fetchone()
        finally:
            con.close()
        return int(aviso["id"])

    return _gravar


def test_avisos_do_periodo_pelo_dia_de_recife_o_mais_recente_primeiro(
    cliente: TestClient, avisos: Callable[..., int]
) -> None:
    avisos(quando="2027-03-08 10:00")
    noite = avisos(quando="2027-03-09 23:30")  # 02:30 UTC do dia 10: continua sendo do dia 9
    manha = avisos(quando="2027-03-09 08:00")
    avisos(quando="2027-03-10 08:00")

    corpo = pedir(cliente, "notificacoes", de="2027-03-09", ate="2027-03-09")

    assert [a["id"] for a in corpo["itens"]] == [noite, manha]
    assert corpo["itens"][0]["nome_cliente"] == "Ana Souza"
    assert "telefone" not in corpo["itens"][0]


def test_avisos_filtrados_por_status_e_tipo(
    cliente: TestClient, avisos: Callable[..., int]
) -> None:
    avisos(quando="2027-03-10 07:00", status="falhou", erro="Conta bloqueada")
    avisos(quando="2027-03-10 07:10", status="ignorada", tipo="concluiu")
    avisos(quando="2027-03-10 07:20", status="lida", tipo="concluiu")

    falhas = pedir(cliente, "notificacoes", status="falhou")
    nao_chegaram = pedir(cliente, "notificacoes", status=["falhou", "ignorada"])
    de_pronto = pedir(cliente, "notificacoes", tipo="concluiu")

    assert [(a["status"], a["erro"]) for a in falhas["itens"]] == [("falhou", "Conta bloqueada")]
    assert nao_chegaram["total"] == 2
    assert {a["status"] for a in de_pronto["itens"]} == {"ignorada", "lida"}


@pytest.mark.parametrize("params", [{"status": "sumiu"}, {"tipo": "agendado"}])
def test_avisos_com_filtro_invalido_da_422(
    cliente: TestClient, pessoas: dict[str, int], params: dict[str, str]
) -> None:
    resposta = como(cliente, "admin").get(f"{API}/historico/notificacoes", params=params)
    assert resposta.status_code == 422


# --- Período e permissões -------------------------------------------------------------------


@pytest.mark.parametrize("rota", ["configuracoes", "notificacoes"])
def test_periodo_de_mais_de_31_dias_da_422(
    cliente: TestClient, pessoas: dict[str, int], rota: str
) -> None:
    resposta = como(cliente, "admin").get(
        f"{API}/historico/{rota}", params={"de": "2027-01-01", "ate": "2027-03-10"}
    )
    assert resposta.status_code == 422
    assert resposta.json()["erro"]["detalhes"][0]["campo"] == "query.ate"


@pytest.mark.parametrize("rota", ["configuracoes", "notificacoes"])
def test_operador_recebe_403(cliente: TestClient, pessoas: dict[str, int], rota: str) -> None:
    resposta = como(cliente, "operador").get(f"{API}/historico/{rota}")
    assert resposta.status_code == 403
