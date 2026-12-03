"""GET /relatorios (seção 10.3): finanças e tempos de um período, só para o admin.

Relógio fixo: quarta, 10/03/2027, 09:00 em Recife (12:00 UTC). Os atendimentos entregues são
gravados direto no banco, com os horários de Recife, e os eventos de início e conclusão de quem
fez; um teste final passa pelas rotas de verdade (entregar e desfazer a entrega).
"""

from collections.abc import Callable
from datetime import UTC, datetime
from itertools import count
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import DictRow

from tests.conftest import RECIFE, Relogio, conectar_banco, entrar

API = "/api/v1"
_PLACAS = count(1)


@pytest.fixture
def pessoas(
    cliente: TestClient, novo_usuario: Callable[..., int], relogio: Relogio
) -> dict[str, int]:
    return {
        "ana": novo_usuario("cliente", email="ana@exemplo.com", nome="Ana Souza"),
        "operador": novo_usuario("operador", email="operador@exemplo.com", nome="Bia Operadora"),
        "outro": novo_usuario("operador", email="outro@exemplo.com", nome="Caio Operador"),
        "admin": novo_usuario("admin", email="admin@exemplo.com", nome="Dona Admin"),
    }


def como(http: TestClient, quem: str) -> TestClient:
    entrar(http, f"{quem}@exemplo.com")
    return http


def utc(local: str) -> str:
    """ "2027-03-10 09:00" de Recife → ISO UTC, no formato gravado no banco."""
    return datetime.fromisoformat(local).replace(tzinfo=RECIFE).astimezone(UTC).isoformat()


@pytest.fixture
def gravar(banco_temporario: str, pessoas: dict[str, int]) -> Callable[..., int]:
    """Grava um atendimento (entregue por padrão) e os eventos de quem iniciou e concluiu."""

    def _gravar(
        *,
        chegada: str = "2027-03-10 08:00",
        inicio: str = "2027-03-10 08:10",
        conclusao: str = "2027-03-10 08:40",
        entrega: str | None = "2027-03-10 08:50",
        preco: int = 3000,
        forma: str | None = "pix",
        servico: tuple[int, str] = (1, "Lavagem simples"),
        iniciou: str = "operador",
        concluiu: str = "operador",
        status: str = "entregue",
    ) -> int:
        con = conectar_banco(banco_temporario)
        try:
            with con:
                linha = con.execute(
                    "INSERT INTO atendimentos (origem, criado_por_id, nome_cliente, placa, modelo, "
                    "servico_id, servico_nome, preco_centavos, data_agendada, status, "
                    "cliente_novo, chegada_em, iniciado_em, concluido_em, entregue_em, "
                    "forma_pagamento, criado_em, atualizado_em) "
                    "VALUES ('balcao', %s, 'Cliente', %s, 'Uno', %s, %s, %s, %s, %s, TRUE, "
                    "%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                    (
                        pessoas["operador"],
                        f"REL{next(_PLACAS):04d}",
                        *servico,
                        preco,
                        chegada[:10],
                        status,
                        utc(chegada),
                        utc(inicio),
                        utc(conclusao),
                        utc(entrega) if entrega else None,
                        forma if entrega else None,
                        utc(chegada),
                        utc(chegada),
                    ),
                ).fetchone()
                atendimento_id = linha["id"]
                for de, para, em, quem in [
                    ("aguardando", "em_lavagem", inicio, iniciou),
                    ("em_lavagem", "concluido", conclusao, concluiu),
                ]:
                    evento(con, atendimento_id, de, para, em, pessoas[quem])
        finally:
            con.close()
        assert atendimento_id is not None
        return atendimento_id

    return _gravar


def evento(
    con: psycopg.Connection[DictRow], atendimento_id: int, de: str, para: str, em: str, quem: int
) -> None:
    con.execute(
        "INSERT INTO atendimento_eventos (atendimento_id, tipo, status_de, status_para, em, "
        "usuario_id) VALUES (%s, 'status', %s, %s, %s, %s)",
        (atendimento_id, de, para, utc(em), quem),
    )


def relatorio(http: TestClient, **params: str) -> dict[str, Any]:
    resposta = como(http, "admin").get(f"{API}/relatorios", params=params)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def do_dia(http: TestClient, dia: str = "2027-03-10") -> dict[str, Any]:
    return relatorio(http, de=dia, ate=dia)


# --- Totais e dias ---------------------------------------------------------------------


def test_totais_e_ticket_medio(cliente: TestClient, gravar: Callable[..., int]) -> None:
    gravar(preco=3000)
    gravar(preco=5000)
    gravar(preco=8000)

    corpo = do_dia(cliente)

    # 16000 ÷ 3 = 5333,33… → 5333 centavos.
    assert corpo["totais"] == {
        "faturamento_centavos": 16000,
        "atendimentos": 3,
        "ticket_medio_centavos": 5333,
    }
    assert corpo["de"] == corpo["ate"] == "2027-03-10"


def test_ticket_medio_arredonda_para_o_centavo_mais_proximo(
    cliente: TestClient, gravar: Callable[..., int]
) -> None:
    gravar(preco=1000)
    gravar(preco=1001)
    gravar(preco=1001)  # 3002 ÷ 3 = 1000,67 → 1001

    assert do_dia(cliente)["totais"]["ticket_medio_centavos"] == 1001


def test_so_os_entregues_contam(cliente: TestClient, gravar: Callable[..., int]) -> None:
    gravar(preco=3000)
    gravar(preco=9900, status="concluido", entrega=None)  # pronto, ainda não retirado

    assert do_dia(cliente)["totais"]["faturamento_centavos"] == 3000


def test_entrega_as_23h30_de_recife_cai_no_dia_de_recife(
    cliente: TestClient, gravar: Callable[..., int]
) -> None:
    # 23:30 de 10/03 em Recife = 02:30 de 11/03 em UTC.
    gravar(
        chegada="2027-03-10 22:00",
        inicio="2027-03-10 22:30",
        conclusao="2027-03-10 23:00",
        entrega="2027-03-10 23:30",
        preco=4500,
    )
    # 00:00 de 11/03 em Recife já é do outro dia.
    gravar(
        chegada="2027-03-10 23:00",
        inicio="2027-03-10 23:10",
        conclusao="2027-03-10 23:40",
        entrega="2027-03-11 00:00",
        preco=1000,
    )

    assert do_dia(cliente, "2027-03-10")["totais"]["faturamento_centavos"] == 4500
    assert do_dia(cliente, "2027-03-11")["totais"]["faturamento_centavos"] == 1000


def test_dia_sem_atendimentos_vem_com_zeros(cliente: TestClient, pessoas: dict[str, int]) -> None:
    corpo = do_dia(cliente)

    assert corpo["totais"] == {
        "faturamento_centavos": 0,
        "atendimentos": 0,
        "ticket_medio_centavos": 0,
    }
    assert corpo["por_dia"] == [
        {"data": "2027-03-10", "faturamento_centavos": 0, "atendimentos": 0}
    ]
    assert corpo["por_tipo"] == []
    assert corpo["por_operador"] == []
    assert [f["forma"] for f in corpo["por_forma"]] == ["pix", "dinheiro", "debito", "credito"]
    assert all(f["atendimentos"] == f["faturamento_centavos"] == 0 for f in corpo["por_forma"])
    vazio = {"media": None, "mediana": None}
    assert corpo["tempos_min"] == {"espera": vazio, "lavagem": vazio, "permanencia": vazio}


def test_serie_diaria_tem_os_dias_vazios(cliente: TestClient, gravar: Callable[..., int]) -> None:
    gravar(
        chegada="2027-03-09 10:00",
        inicio="2027-03-09 10:05",
        conclusao="2027-03-09 10:35",
        entrega="2027-03-09 10:40",
        preco=5000,
    )

    corpo = relatorio(cliente, de="2027-03-08", ate="2027-03-10")

    assert corpo["por_dia"] == [
        {"data": "2027-03-08", "faturamento_centavos": 0, "atendimentos": 0},
        {"data": "2027-03-09", "faturamento_centavos": 5000, "atendimentos": 1},
        {"data": "2027-03-10", "faturamento_centavos": 0, "atendimentos": 0},
    ]


def test_sem_periodo_e_hoje_e_com_uma_data_e_aquele_dia(
    cliente: TestClient, gravar: Callable[..., int]
) -> None:
    gravar(preco=3000)

    assert relatorio(cliente)["de"] == "2027-03-10"
    assert relatorio(cliente)["totais"]["atendimentos"] == 1
    so_de = relatorio(cliente, de="2027-03-09")
    assert (so_de["de"], so_de["ate"], so_de["totais"]["atendimentos"]) == (
        "2027-03-09",
        "2027-03-09",
        0,
    )


# --- Período inválido ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "campo"),
    [
        ({"de": "2027-03-10", "ate": "2027-03-09"}, "query.ate"),  # de > ate
        ({"de": "2027-02-01", "ate": "2027-03-04"}, "query.ate"),  # 32 dias
        ({"de": "10/03/2027", "ate": "2027-03-10"}, "query.de"),  # formato errado
        ({"de": "2027-03-10", "ate": "2027-02-30"}, "query.ate"),  # data que não existe
    ],
)
def test_periodo_invalido_da_422(
    cliente: TestClient, pessoas: dict[str, int], params: dict[str, str], campo: str
) -> None:
    resposta = como(cliente, "admin").get(f"{API}/relatorios", params=params)

    assert resposta.status_code == 422
    erro = resposta.json()["erro"]
    assert erro["codigo"] == "dados_invalidos"
    assert [d["campo"] for d in erro["detalhes"]] == [campo]


def test_31_dias_ainda_vale(cliente: TestClient, pessoas: dict[str, int]) -> None:
    corpo = relatorio(cliente, de="2027-02-01", ate="2027-03-03")

    assert len(corpo["por_dia"]) == 31


# --- Agrupamentos ----------------------------------------------------------------------


def test_por_tipo_por_forma_e_por_operador(cliente: TestClient, gravar: Callable[..., int]) -> None:
    gravar(preco=3000, forma="pix", servico=(1, "Lavagem simples"))
    gravar(preco=3000, forma="dinheiro", servico=(1, "Lavagem simples"), iniciou="outro")
    gravar(
        preco=8000,
        forma="credito",
        servico=(3, "Lavagem completa com cera"),
        iniciou="outro",
        concluiu="outro",
    )

    corpo = do_dia(cliente)

    assert corpo["por_tipo"] == [
        {
            "servico_id": 3,
            "nome": "Lavagem completa com cera",
            "atendimentos": 1,
            "faturamento_centavos": 8000,
        },
        {
            "servico_id": 1,
            "nome": "Lavagem simples",
            "atendimentos": 2,
            "faturamento_centavos": 6000,
        },
    ]
    assert corpo["por_forma"] == [
        {"forma": "pix", "atendimentos": 1, "faturamento_centavos": 3000},
        {"forma": "dinheiro", "atendimentos": 1, "faturamento_centavos": 3000},
        {"forma": "debito", "atendimentos": 0, "faturamento_centavos": 0},
        {"forma": "credito", "atendimentos": 1, "faturamento_centavos": 8000},
    ]
    nomes = {o["nome"]: (o["iniciados"], o["concluidos"]) for o in corpo["por_operador"]}
    assert nomes == {"Caio Operador": (2, 1), "Bia Operadora": (1, 2)}
    assert [o["nome"] for o in corpo["por_operador"]] == ["Bia Operadora", "Caio Operador"]


def test_operador_conta_so_o_ultimo_inicio_de_cada_atendimento(
    cliente: TestClient, gravar: Callable[..., int], banco_temporario: str, pessoas: dict[str, int]
) -> None:
    # Caio inicia, desfaz e Bia inicia de novo: o início que valeu é o da Bia.
    atendimento_id = gravar(iniciou="outro")
    con = conectar_banco(banco_temporario)
    with con:
        evento(
            con, atendimento_id, "em_lavagem", "aguardando", "2027-03-10 08:11", pessoas["outro"]
        )
        evento(
            con, atendimento_id, "aguardando", "em_lavagem", "2027-03-10 08:12", pessoas["operador"]
        )
    con.close()

    corpo = do_dia(cliente)

    assert [(o["nome"], o["iniciados"], o["concluidos"]) for o in corpo["por_operador"]] == [
        ("Bia Operadora", 1, 1)
    ]


# --- Tempos ----------------------------------------------------------------------------


def test_tempos_media_e_mediana(cliente: TestClient, gravar: Callable[..., int]) -> None:
    # Esperas de 10, 20 e 30 min; lavagens de 30 min; permanências 50, 60 e 70 min.
    for espera in (10, 20, 30):
        gravar(
            chegada="2027-03-10 08:00",
            inicio=f"2027-03-10 08:{espera:02d}",
            conclusao=f"2027-03-10 {8 + (espera + 30) // 60:02d}:{(espera + 30) % 60:02d}",
            entrega=f"2027-03-10 {8 + (espera + 40) // 60:02d}:{(espera + 40) % 60:02d}",
        )

    tempos = do_dia(cliente)["tempos_min"]

    assert tempos == {
        "espera": {"media": 20, "mediana": 20},
        "lavagem": {"media": 30, "mediana": 30},
        "permanencia": {"media": 60, "mediana": 60},
    }


def test_carro_que_fica_para_o_outro_dia_puxa_a_media_mas_nao_a_mediana(
    cliente: TestClient, gravar: Callable[..., int]
) -> None:
    gravar(chegada="2027-03-10 08:00", entrega="2027-03-10 08:50")  # 50 min
    gravar(chegada="2027-03-10 08:00", entrega="2027-03-10 09:00")  # 60 min
    # Chegou ontem às 17:00, pronto às 17:40, retirado hoje às 08:00: 900 min no lava-jato.
    gravar(
        chegada="2027-03-09 17:00",
        inicio="2027-03-09 17:10",
        conclusao="2027-03-09 17:40",
        entrega="2027-03-10 08:00",
    )

    permanencia = do_dia(cliente)["tempos_min"]["permanencia"]

    assert permanencia == {"media": round((50 + 60 + 900) / 3), "mediana": 60}
    assert permanencia["media"] != permanencia["mediana"]


# --- Acesso ----------------------------------------------------------------------------


@pytest.mark.parametrize("papel", ["operador", "ana"])
def test_operador_e_cliente_recebem_403(
    cliente: TestClient, pessoas: dict[str, int], papel: str
) -> None:
    resposta = como(cliente, papel).get(f"{API}/relatorios")

    assert resposta.status_code == 403
    assert resposta.json()["erro"]["codigo"] == "sem_permissao"


def test_sem_sessao_recebe_401(cliente: TestClient) -> None:
    assert cliente.get(f"{API}/relatorios").status_code == 401


# --- Pelas rotas de verdade ------------------------------------------------------------


def test_entrega_pelas_rotas_conta_e_desfazer_tira(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    op = como(cliente, "operador")
    criado = op.post(
        f"{API}/atendimentos",
        json={"nome": "Caio", "placa": "XYZ9A88", "modelo": "Uno", "servico_id": 2},
    )
    assert criado.status_code == 201, criado.text
    atendimento_id = criado.json()["id"]
    relogio.avancar(5)
    assert op.post(f"{API}/fila/proximo", json={}).status_code == 200
    relogio.avancar(60)
    rota = f"{API}/atendimentos/{atendimento_id}/status"
    assert op.patch(rota, json={"status": "concluido"}).status_code == 200
    relogio.avancar(10)
    assert (
        op.patch(rota, json={"status": "entregue", "forma_pagamento": "debito"}).status_code == 200
    )

    corpo = do_dia(cliente)
    assert corpo["totais"] == {
        "faturamento_centavos": 5000,
        "atendimentos": 1,
        "ticket_medio_centavos": 5000,
    }
    assert corpo["tempos_min"] == {
        "espera": {"media": 5, "mediana": 5},
        "lavagem": {"media": 60, "mediana": 60},
        "permanencia": {"media": 75, "mediana": 75},
    }
    assert corpo["por_operador"] == [
        {
            "usuario_id": pessoas["operador"],
            "nome": "Bia Operadora",
            "iniciados": 1,
            "concluidos": 1,
        }
    ]

    relogio.avancar(1)
    assert como(cliente, "operador").patch(rota, json={"status": "concluido"}).status_code == 200
    assert do_dia(cliente)["totais"]["atendimentos"] == 0
