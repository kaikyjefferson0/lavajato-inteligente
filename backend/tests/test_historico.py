"""GET /historico/atendimentos e o detalhe com a linha do tempo (seção 10.4), só para o admin.

Relógio fixo: quarta, 10/03/2027, 09:00 em Recife (12:00 UTC). Os atendimentos são gravados direto
no banco; o teste da linha do tempo passa pelas rotas de verdade (iniciar, desfazer e entregar).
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
        "ana": novo_usuario("cliente", email="ana@exemplo.com", nome="Ana Souza"),
        "operador": novo_usuario("operador", email="operador@exemplo.com", nome="Bia Operadora"),
        "outro": novo_usuario("operador", email="outro@exemplo.com", nome="Caio Operador"),
        "admin": novo_usuario("admin", email="admin@exemplo.com", nome="Dona Admin"),
    }


def como(http: TestClient, quem: str) -> TestClient:
    entrar(http, f"{quem}@exemplo.com")
    return http


def utc(local: str) -> str:
    return datetime.fromisoformat(local).replace(tzinfo=RECIFE).astimezone(UTC).isoformat()


@pytest.fixture
def gravar(banco_temporario: str, pessoas: dict[str, int]) -> Callable[..., int]:
    """Grava um atendimento de balcão (entregue por padrão) e, se `quem`, o evento de início."""

    def _gravar(
        *,
        dia: str = "2027-03-10",
        chegada: str = "08:00",
        nome: str = "Cliente",
        placa: str | None = None,
        status: str = "entregue",
        servico: tuple[int, str] = (1, "Lavagem simples"),
        quem: str | None = None,
    ) -> int:
        con = conectar_banco(banco_temporario)
        quando = utc(f"{dia} {chegada}")
        entregue = status == "entregue"
        try:
            with con:
                linha = con.execute(
                    "INSERT INTO atendimentos (origem, criado_por_id, nome_cliente, placa, modelo, "
                    "servico_id, servico_nome, preco_centavos, data_agendada, status, "
                    "cliente_novo, chegada_em, entregue_em, forma_pagamento, criado_em, "
                    "atualizado_em) VALUES ('balcao', %s, %s, %s, 'Uno', %s, %s, 3000, %s, %s, "
                    "TRUE, %s, %s, %s, %s, %s) RETURNING id",
                    (
                        pessoas["operador"],
                        nome,
                        placa or f"HIS{next(_PLACAS):04d}",
                        *servico,
                        dia,
                        status,
                        quando,
                        quando if entregue else None,
                        "pix" if entregue else None,
                        quando,
                        quando,
                    ),
                ).fetchone()
                if quem:
                    con.execute(
                        "INSERT INTO atendimento_eventos (atendimento_id, tipo, status_de, "
                        "status_para, em, usuario_id) "
                        "VALUES (%s, 'status', 'aguardando', 'em_lavagem', %s, %s)",
                        (linha["id"], quando, pessoas[quem]),
                    )
        finally:
            con.close()
        return int(linha["id"])

    return _gravar


def historico(http: TestClient, **params: Any) -> dict[str, Any]:
    resposta = como(http, "admin").get(f"{API}/historico/atendimentos", params=params)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def nomes(corpo: dict[str, Any]) -> list[str]:
    return [item["nome_cliente"] for item in corpo["itens"]]


# --- Período e ordem -------------------------------------------------------------------


def test_sem_periodo_e_hoje_e_o_mais_recente_vem_primeiro(
    cliente: TestClient, gravar: Callable[..., int]
) -> None:
    gravar(nome="Cedo", chegada="07:00")
    gravar(nome="Tarde", chegada="15:00")
    gravar(nome="Ontem", dia="2027-03-09")

    corpo = historico(cliente)

    assert nomes(corpo) == ["Tarde", "Cedo"]
    assert corpo["total"] == 2
    assert corpo["pagina"] == 1
    assert corpo["por_pagina"] == 20
    # O admin vê o preço e a forma de pagamento.
    assert corpo["itens"][0]["preco_centavos"] == 3000
    assert corpo["itens"][0]["forma_pagamento"] == "pix"


def test_periodo_inclui_os_dois_dias_e_o_dia_e_o_do_atendimento(
    cliente: TestClient, gravar: Callable[..., int]
) -> None:
    gravar(nome="Dia 8", dia="2027-03-08")
    gravar(nome="Dia 9", dia="2027-03-09")
    # 23:30 de Recife é 02:30 UTC do dia seguinte: continua sendo do dia 9.
    gravar(nome="Dia 9 à noite", dia="2027-03-09", chegada="23:30")
    gravar(nome="Dia 10", dia="2027-03-10")

    corpo = historico(cliente, de="2027-03-08", ate="2027-03-09")

    assert nomes(corpo) == ["Dia 9 à noite", "Dia 9", "Dia 8"]


@pytest.mark.parametrize(
    ("params", "campo"),
    [
        ({"de": "2027-03-10", "ate": "2027-03-01"}, "query.ate"),
        ({"de": "2027-01-01", "ate": "2027-03-10"}, "query.ate"),
        ({"de": "ontem"}, "query.de"),
    ],
)
def test_periodo_invalido_da_422_no_campo(
    cliente: TestClient, pessoas: dict[str, int], params: dict[str, str], campo: str
) -> None:
    resposta = como(cliente, "admin").get(f"{API}/historico/atendimentos", params=params)

    assert resposta.status_code == 422
    erro = resposta.json()["erro"]
    assert erro["codigo"] == "dados_invalidos"
    assert erro["detalhes"][0]["campo"] == campo


# --- Filtros ---------------------------------------------------------------------------


def test_filtra_por_status_repetido_e_por_tipo(
    cliente: TestClient, gravar: Callable[..., int]
) -> None:
    gravar(nome="Entregue simples")
    gravar(nome="Cancelado", status="cancelado")
    gravar(nome="Faltou", status="nao_compareceu")
    gravar(nome="Entregue completa", servico=(2, "Lavagem completa"))

    assert sorted(nomes(historico(cliente, status=["cancelado", "nao_compareceu"]))) == [
        "Cancelado",
        "Faltou",
    ]
    assert nomes(historico(cliente, servico_id=2)) == ["Entregue completa"]
    assert nomes(historico(cliente, status="entregue", servico_id=1)) == ["Entregue simples"]


def test_status_invalido_da_422(cliente: TestClient, pessoas: dict[str, int]) -> None:
    resposta = como(cliente, "admin").get(
        f"{API}/historico/atendimentos", params={"status": "sumiu"}
    )
    assert resposta.status_code == 422


def test_filtra_por_operador_que_iniciou(
    cliente: TestClient, gravar: Callable[..., int], pessoas: dict[str, int]
) -> None:
    gravar(nome="Da Bia", quem="operador")
    gravar(nome="Do Caio", quem="outro")
    gravar(nome="Sem ninguém")

    assert nomes(historico(cliente, operador_id=pessoas["outro"])) == ["Do Caio"]


@pytest.mark.parametrize(
    ("busca", "esperados"),
    [
        ("jose", ["José Álvaro"]),
        ("ÁLVA", ["José Álvaro"]),
        ("abc-1", ["Bruno"]),
        ("abc 1d", ["Bruno"]),
        ("d23", ["Bruno"]),
        ("%", []),
    ],
)
def test_busca_por_nome_sem_acento_ou_parte_da_placa(
    cliente: TestClient, gravar: Callable[..., int], busca: str, esperados: list[str]
) -> None:
    gravar(nome="José Álvaro", placa="XYZ9A88")
    gravar(nome="Bruno", placa="ABC1D23")

    assert nomes(historico(cliente, busca=busca)) == esperados


# --- Paginação ------------------------------------------------------------------------


def test_paginacao_no_servidor_com_o_total(cliente: TestClient, gravar: Callable[..., int]) -> None:
    for i in range(5):
        gravar(nome=f"C{i}", chegada=f"0{i + 1}:00")

    primeira = historico(cliente, por_pagina=2)
    terceira = historico(cliente, por_pagina=2, pagina=3)
    alem = historico(cliente, por_pagina=2, pagina=4)

    assert nomes(primeira) == ["C4", "C3"]
    assert nomes(terceira) == ["C0"]
    assert alem["itens"] == []
    assert primeira["total"] == terceira["total"] == alem["total"] == 5


@pytest.mark.parametrize("params", [{"pagina": 0}, {"por_pagina": 0}, {"por_pagina": 101}])
def test_paginacao_fora_da_faixa_da_422(
    cliente: TestClient, pessoas: dict[str, int], params: dict[str, int]
) -> None:
    resposta = como(cliente, "admin").get(f"{API}/historico/atendimentos", params=params)
    assert resposta.status_code == 422


# --- Detalhe e linha do tempo -----------------------------------------------------------


def test_linha_do_tempo_pelas_rotas_com_desfazer_e_aviso(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    op = como(cliente, "operador")
    criado = op.post(
        f"{API}/atendimentos",
        json={"nome": "Caio", "placa": "XYZ9A88", "modelo": "Uno", "servico_id": 2},
    )
    assert criado.status_code == 201, criado.text
    atendimento_id = criado.json()["id"]
    rota = f"{API}/atendimentos/{atendimento_id}/status"
    relogio.avancar(5)
    assert op.post(f"{API}/fila/proximo", json={}).status_code == 200
    relogio.avancar(1)
    desfeito = op.patch(rota, json={"status": "aguardando", "status_atual": "em_lavagem"})
    assert desfeito.status_code == 200, desfeito.text

    outro = como(cliente, "outro")
    relogio.avancar(1)
    assert outro.post(f"{API}/fila/proximo", json={}).status_code == 200

    resposta = como(cliente, "admin").get(f"{API}/historico/atendimentos/{atendimento_id}")
    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()

    assert corpo["placa"] == "XYZ9A88"
    assert corpo["preco_centavos"] == 5000
    passos = [
        (e["tipo"], e["status_para"], (e["usuario"] or {}).get("nome")) for e in corpo["eventos"]
    ]
    assert passos == [
        ("criado", "aguardando", "Bia Operadora"),
        ("status", "em_lavagem", "Bia Operadora"),
        ("status", "aguardando", "Bia Operadora"),
        ("status", "em_lavagem", "Caio Operador"),
    ]
    assert corpo["eventos"][1]["detalhe"]["posicao"] == 1
    # Balcão sem consentimento: cada aviso "iniciou" fica registrado como ignorado, com o motivo.
    assert [(a["tipo"], a["status"], a["erro_codigo"]) for a in corpo["avisos"]] == [
        ("iniciou", "ignorada", "sem_consentimento"),
        ("iniciou", "ignorada", "sem_consentimento"),
    ]
    assert "telefone" not in corpo["avisos"][0]


def test_detalhe_de_atendimento_que_nao_existe_da_404(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    resposta = como(cliente, "admin").get(f"{API}/historico/atendimentos/999")
    assert resposta.status_code == 404
    assert resposta.json()["erro"]["codigo"] == "nao_encontrado"


# --- Permissões ------------------------------------------------------------------------


@pytest.mark.parametrize("papel", ["ana", "operador"])
@pytest.mark.parametrize("rota", ["/historico/atendimentos", "/historico/atendimentos/1"])
def test_cliente_e_operador_recebem_403(
    cliente: TestClient, pessoas: dict[str, int], papel: str, rota: str
) -> None:
    resposta = como(cliente, papel).get(f"{API}{rota}")

    assert resposta.status_code == 403
    assert resposta.json()["erro"]["codigo"] == "sem_permissao"


def test_sem_sessao_recebe_401(cliente: TestClient) -> None:
    assert cliente.get(f"{API}/historico/atendimentos").status_code == 401
