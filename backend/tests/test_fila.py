"""GET /fila, POST /fila/proximo, as transições da lavagem e a busca por placa.

Todo teste usa o relógio fixo (`relogio`): quarta, 10/03/2027, 09:00 em Recife.
Cliente "antigo" = placa (balcão) ou conta com um atendimento concluído num dia anterior.
"""

import json
import sqlite3
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import Relogio, entrar

API = "/api/v1"
Consultar = Callable[..., list[sqlite3.Row]]


@pytest.fixture
def pessoas(
    cliente: TestClient, novo_usuario: Callable[..., int], relogio: Relogio
) -> dict[str, int]:
    return {
        "ana": novo_usuario("cliente", email="ana@exemplo.com", nome="Ana Souza"),
        "operador": novo_usuario("operador", email="operador@exemplo.com"),
        "admin": novo_usuario("admin", email="admin@exemplo.com"),
    }


@pytest.fixture
def ja_veio(banco_temporario: Path, pessoas: dict[str, int]) -> Callable[..., None]:
    """Grava uma lavagem entregue em 01/03 para a placa (ou a conta): vira cliente antigo."""

    def _gravar(placa: str, usuario_id: int | None = None) -> None:
        con = sqlite3.connect(banco_temporario)
        try:
            with con:
                con.execute(
                    "INSERT INTO atendimentos (origem, usuario_id, criado_por_id, nome_cliente, "
                    "placa, modelo, servico_id, servico_nome, preco_centavos, agendado_para, "
                    "data_agendada, horario_agendado, status, cliente_novo, chegada_em, "
                    "iniciado_em, concluido_em, entregue_em, forma_pagamento, criado_em, "
                    "atualizado_em) VALUES (?, ?, ?, 'Antes', ?, 'Gol', 1, 'Lavagem simples', "
                    "3000, ?, '2027-03-01', ?, 'entregue', 1, ?, ?, ?, ?, 'pix', ?, ?)",
                    (
                        "app" if usuario_id else "balcao",
                        usuario_id,
                        pessoas["operador"],
                        placa,
                        "2027-03-01T12:00:00+00:00" if usuario_id else None,
                        "09:00" if usuario_id else None,
                        *["2027-03-01T12:00:00+00:00"] * 6,
                    ),
                )
        finally:
            con.close()

    return _gravar


def como(http: TestClient, quem: str) -> TestClient:
    entrar(http, f"{quem}@exemplo.com")
    return http


def erro(resposta: Any) -> str:
    return resposta.json()["erro"]["codigo"]


def no_balcao(http: TestClient, nome: str, placa: str) -> dict[str, Any]:
    resposta = http.post(
        f"{API}/atendimentos",
        json={"nome": nome, "placa": placa, "modelo": "Uno", "servico_id": 1},
    )
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def iniciar(http: TestClient) -> Any:
    return http.post(f"{API}/fila/proximo", json={})


def status(http: TestClient, atendimento_id: int, novo: str, **extra: Any) -> Any:
    return http.patch(f"{API}/atendimentos/{atendimento_id}/status", json={"status": novo, **extra})


def montar_fila(http: TestClient, relogio: Relogio, ja_veio: Callable[..., None]) -> dict[str, int]:
    """2 antigos e 3 novos fazem check-in, um por minuto: Antigo1, Antigo2, Novo1, Novo2, Novo3."""
    ids: dict[str, int] = {}
    for nome, placa, antigo in [
        ("Antigo1", "AAA1111", True),
        ("Antigo2", "AAA2222", True),
        ("Novo1", "NNN1111", False),
        ("Novo2", "NNN2222", False),
        ("Novo3", "NNN3333", False),
    ]:
        if antigo:
            ja_veio(placa)
        ids[nome] = no_balcao(http, nome, placa)["id"]
        relogio.avancar(1)
    return ids


# --- GET /fila (equipe) ------------------------------------------------------------------


def test_fila_da_equipe_mostra_a_ordem_com_o_motivo(
    cliente: TestClient,
    pessoas: dict[str, int],
    relogio: Relogio,
    ja_veio: Callable[..., None],
) -> None:
    op = como(cliente, "operador")
    montar_fila(op, relogio, ja_veio)

    corpo = op.get(f"{API}/fila").json()

    assert corpo["visao"] == "equipe"
    assert (corpo["vagas"], corpo["prioridade_n"]) == (2, 2)
    ordem = [(i["posicao"], i["atendimento"]["nome_cliente"], i["motivo"]) for i in corpo["ordem"]]
    assert ordem == [
        (1, "Novo1", "primeira_visita"),
        (2, "Novo2", "primeira_visita"),
        (3, "Antigo1", "vez_dos_antigos"),
        (4, "Novo3", "primeira_visita"),
        (5, "Antigo2", "ordem_de_chegada"),
    ]
    primeiro = corpo["ordem"][0]["atendimento"]
    assert (primeiro["placa"], primeiro["modelo"], primeiro["servico_nome"]) == (
        "NNN1111",
        "Uno",
        "Lavagem simples",
    )
    assert primeiro["cliente_novo"] is True
    assert primeiro["chegada_em"] == "2027-03-10T12:02:00+00:00"
    assert primeiro["preco_centavos"] is None  # D16
    assert (corpo["em_lavagem"], corpo["concluidos"]) == ([], [])


def test_fila_mostra_em_lavagem_e_os_prontos(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio, consultar: Consultar
) -> None:
    op = como(cliente, "operador")
    no_balcao(op, "Primeiro", "PPP1111")
    no_balcao(op, "Segundo", "SSS2222")
    lavando = iniciar(op).json()
    relogio.avancar(10)
    pronto = iniciar(op).json()
    relogio.avancar(20)
    assert status(op, pronto["id"], "concluido").status_code == 200

    corpo = op.get(f"{API}/fila").json()

    assert [a["id"] for a in corpo["em_lavagem"]] == [lavando["id"]]
    assert corpo["em_lavagem"][0]["iniciado_em"] == "2027-03-10T12:00:00+00:00"
    assert [a["id"] for a in corpo["concluidos"]] == [pronto["id"]]
    assert corpo["concluidos"][0]["concluido_em"] == "2027-03-10T12:30:00+00:00"
    # O operador vê o valor a cobrar só nos prontos (D16), nunca o preco_centavos.
    assert corpo["concluidos"][0]["valor_a_cobrar_centavos"] == 3000
    assert corpo["concluidos"][0]["preco_centavos"] is None
    # No dia seguinte, o pronto de ontem continua na lista até ser entregue.
    relogio.ir_para("2027-03-11 09:00")
    assert [a["id"] for a in op.get(f"{API}/fila").json()["concluidos"]] == [pronto["id"]]


# --- POST /fila/proximo ------------------------------------------------------------------


def test_iniciar_segue_a_ordem_novo_novo_antigo_novo_antigo(
    cliente: TestClient,
    pessoas: dict[str, int],
    relogio: Relogio,
    ja_veio: Callable[..., None],
    configurar: Callable[..., None],
    consultar: Consultar,
) -> None:
    configurar(vagas="5")
    op = como(cliente, "operador")
    montar_fila(op, relogio, ja_veio)

    iniciados = []
    for _ in range(5):
        resposta = iniciar(op)
        assert resposta.status_code == 200, resposta.text
        assert resposta.json()["status"] == "em_lavagem"
        iniciados.append(resposta.json()["nome_cliente"])
        relogio.avancar(1)

    assert iniciados == ["Novo1", "Novo2", "Antigo1", "Novo3", "Antigo2"]
    eventos = consultar(
        "SELECT a.nome_cliente, e.usuario_id, e.detalhe FROM atendimento_eventos e "
        "JOIN atendimentos a ON a.id = e.atendimento_id "
        "WHERE e.status_para = 'em_lavagem' ORDER BY e.id"
    )
    assert [(e["nome_cliente"], json.loads(e["detalhe"])["motivo"]) for e in eventos] == [
        ("Novo1", "primeira_visita"),
        ("Novo2", "primeira_visita"),
        ("Antigo1", "vez_dos_antigos"),
        ("Novo3", "primeira_visita"),
        ("Antigo2", "ordem_de_chegada"),
    ]
    assert {e["usuario_id"] for e in eventos} == {pessoas["operador"]}


def test_iniciar_grava_iniciado_em_com_o_agora(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    op = como(cliente, "operador")
    no_balcao(op, "Carlos", "CCC1111")
    relogio.avancar(7)

    corpo = iniciar(op).json()

    assert corpo["iniciado_em"] == "2027-03-10T12:07:00+00:00"


def test_sequencia_herdada_do_dia_vale_no_proximo(
    cliente: TestClient,
    pessoas: dict[str, int],
    relogio: Relogio,
    ja_veio: Callable[..., None],
    configurar: Callable[..., None],
) -> None:
    """Dois novos já foram iniciados hoje; depois chega um antigo e um novo: o antigo vai antes."""
    configurar(vagas="5")
    op = como(cliente, "operador")
    no_balcao(op, "Novo1", "NNN1111")
    no_balcao(op, "Novo2", "NNN2222")
    iniciar(op)
    iniciar(op)
    relogio.avancar(5)
    ja_veio("AAA1111")
    no_balcao(op, "Antigo1", "AAA1111")
    relogio.avancar(1)
    no_balcao(op, "Novo3", "NNN3333")

    assert iniciar(op).json()["nome_cliente"] == "Antigo1"


def test_fila_vazia_da_409(cliente: TestClient, pessoas: dict[str, int]) -> None:
    resposta = iniciar(como(cliente, "operador"))

    assert resposta.status_code == 409
    assert erro(resposta) == "fila_vazia"


def test_vagas_cheias_da_409(
    cliente: TestClient, pessoas: dict[str, int], configurar: Callable[..., None]
) -> None:
    configurar(vagas="1")
    op = como(cliente, "operador")
    no_balcao(op, "Primeiro", "PPP1111")
    no_balcao(op, "Segundo", "SSS2222")
    assert iniciar(op).status_code == 200

    resposta = iniciar(op)

    assert resposta.status_code == 409
    assert erro(resposta) == "vagas_cheias"
    assert "1 de 1" in resposta.json()["erro"]["mensagem"]
    # Concluir libera a vaga.
    lavando = op.get(f"{API}/fila").json()["em_lavagem"][0]
    assert status(op, lavando["id"], "concluido").status_code == 200
    assert iniciar(op).json()["nome_cliente"] == "Segundo"


def test_admin_tambem_inicia(cliente: TestClient, pessoas: dict[str, int]) -> None:
    adm = como(cliente, "admin")
    no_balcao(adm, "Carlos", "CCC1111")

    assert iniciar(adm).status_code == 200


def _dois_ao_mesmo_tempo(cliente: TestClient) -> list[int]:
    app = cliente.app
    um, outro = TestClient(app), TestClient(app)  # cada um com o próprio cookie
    como(um, "operador")
    como(outro, "admin")
    largada = threading.Barrier(2)

    def tentar(http: TestClient) -> int:
        largada.wait()
        return iniciar(http).status_code

    with ThreadPoolExecutor(max_workers=2) as grupo:
        return sorted(grupo.map(tentar, [um, outro]))


def test_dois_operadores_juntos_com_uma_vaga_livre_so_um_inicia(
    cliente: TestClient, pessoas: dict[str, int], configurar: Callable[..., None]
) -> None:
    configurar(vagas="1")
    op = como(cliente, "operador")
    no_balcao(op, "Primeiro", "PPP1111")
    no_balcao(op, "Segundo", "SSS2222")

    assert _dois_ao_mesmo_tempo(cliente) == [200, 409]
    corpo = op.get(f"{API}/fila").json()
    assert [a["nome_cliente"] for a in corpo["em_lavagem"]] == ["Primeiro"]
    assert [i["atendimento"]["nome_cliente"] for i in corpo["ordem"]] == ["Segundo"]


def test_dois_operadores_juntos_nunca_iniciam_o_mesmo_carro(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    op = como(cliente, "operador")
    unico = no_balcao(op, "Único", "UUU1111")

    assert _dois_ao_mesmo_tempo(cliente) == [200, 409]
    eventos = consultar(
        "SELECT 1 FROM atendimento_eventos WHERE atendimento_id = ? AND status_para = 'em_lavagem'",
        unico["id"],
    )
    assert len(eventos) == 1


def test_patch_nao_inicia_lavagem(cliente: TestClient, pessoas: dict[str, int]) -> None:
    """D9: aguardando → em_lavagem só pelo POST /fila/proximo."""
    op = como(cliente, "operador")
    carro = no_balcao(op, "Carlos", "CCC1111")

    resposta = status(op, carro["id"], "em_lavagem")

    assert resposta.status_code == 409
    assert erro(resposta) == "transicao_invalida"
    assert "Iniciar lavagem" in resposta.json()["erro"]["mensagem"]


# --- GET /fila (cliente) -----------------------------------------------------------------


def test_cliente_ve_so_a_propria_posicao(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio, ja_veio: Callable[..., None]
) -> None:
    ja_veio("ABC1D23", usuario_id=pessoas["ana"])  # Ana é cliente antiga
    ana = como(cliente, "ana")
    pedido = ana.post(
        f"{API}/atendimentos",
        json={
            "servico_id": 1,
            "data": "2027-03-10",
            "horario": "10:00",
            "placa": "ABC1D23",
            "modelo": "Gol",
        },
    ).json()
    assert ana.get(f"{API}/fila").json() == {
        "visao": "cliente",
        "meu": {
            "atendimento_id": pedido["id"],
            "status": "agendado",
            "posicao": None,
            "previsto": None,
            "minutos_restantes": None,
            "atrasado": None,
        },
        "previsao_ativa": False,
    }

    op = como(cliente, "operador")
    no_balcao(op, "Novo Balcão", "NNN1111")
    relogio.avancar(1)
    assert status(op, pedido["id"], "aguardando").status_code == 200
    relogio.avancar(1)
    no_balcao(op, "Outro Novo", "NNN2222")

    resposta = como(cliente, "ana").get(f"{API}/fila")

    assert resposta.status_code == 200
    # Antiga: os dois novos passam na frente (N=2), ela é a 3ª.
    assert resposta.json() == {
        "visao": "cliente",
        "meu": {
            "atendimento_id": pedido["id"],
            "status": "aguardando",
            "posicao": 3,
            "previsto": None,
            "minutos_restantes": None,
            "atrasado": None,
        },
        "previsao_ativa": False,
    }
    for de_outro in ("Novo Balcão", "NNN1111", "Outro Novo", "NNN2222"):
        assert de_outro not in resposta.text

    iniciar(como(cliente, "operador"))
    iniciar(cliente)
    assert como(cliente, "ana").get(f"{API}/fila").json()["meu"]["posicao"] == 1


def test_cliente_lavando_e_pronto_sem_posicao(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    ana = como(cliente, "ana")
    pedido = ana.post(
        f"{API}/atendimentos",
        json={
            "servico_id": 1,
            "data": "2027-03-10",
            "horario": "10:00",
            "placa": "ABC1D23",
            "modelo": "Gol",
        },
    ).json()
    op = como(cliente, "operador")
    status(op, pedido["id"], "aguardando")
    iniciar(op)
    assert como(cliente, "ana").get(f"{API}/fila").json()["meu"] == {
        "atendimento_id": pedido["id"],
        "status": "em_lavagem",
        "posicao": None,
        "previsto": None,
        "minutos_restantes": None,
        "atrasado": None,
    }

    status(como(cliente, "operador"), pedido["id"], "concluido")

    assert como(cliente, "ana").get(f"{API}/fila").json()["meu"]["status"] == "concluido"


def test_cliente_sem_pedido_ativo(cliente: TestClient, pessoas: dict[str, int]) -> None:
    assert como(cliente, "ana").get(f"{API}/fila").json() == {
        "visao": "cliente",
        "meu": None,
        "previsao_ativa": False,
    }


def test_fila_exige_sessao(cliente: TestClient) -> None:
    assert cliente.get(f"{API}/fila").status_code == 401
    assert iniciar(cliente).status_code == 401


# --- Concluir, cancelar em lavagem e desfazer o Concluir ---------------------------------


def _lavando(http: TestClient) -> dict[str, Any]:
    op = como(http, "operador")
    no_balcao(op, "Carlos", "CCC1111")
    return iniciar(op).json()


def test_concluir_grava_concluido_em_e_o_evento(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio, consultar: Consultar
) -> None:
    lavando = _lavando(cliente)
    relogio.avancar(25)

    resposta = status(cliente, lavando["id"], "concluido", status_atual="em_lavagem")

    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["status"] == "concluido"
    assert resposta.json()["concluido_em"] == "2027-03-10T12:25:00+00:00"
    ultimo = consultar(
        "SELECT * FROM atendimento_eventos WHERE atendimento_id = ? ORDER BY id DESC LIMIT 1",
        lavando["id"],
    )[0]
    assert (ultimo["status_de"], ultimo["status_para"], ultimo["usuario_id"]) == (
        "em_lavagem",
        "concluido",
        pessoas["operador"],
    )


def test_concluir_so_quem_esta_lavando(cliente: TestClient, pessoas: dict[str, int]) -> None:
    op = como(cliente, "operador")
    carro = no_balcao(op, "Carlos", "CCC1111")

    resposta = status(op, carro["id"], "concluido")

    assert resposta.status_code == 409
    assert erro(resposta) == "transicao_invalida"


def test_cancelar_em_lavagem(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    lavando = _lavando(cliente)

    resposta = status(cliente, lavando["id"], "cancelado", status_atual="em_lavagem")

    assert resposta.status_code == 200
    assert resposta.json()["status"] == "cancelado"
    assert resposta.json()["cancelado_em"] == "2027-03-10T12:00:00+00:00"
    # A vaga ficou livre e o evento foi gravado.
    assert cliente.get(f"{API}/fila").json()["em_lavagem"] == []
    assert (
        consultar(
            "SELECT status_de FROM atendimento_eventos WHERE atendimento_id = ? "
            "AND status_para = 'cancelado'",
            lavando["id"],
        )[0]["status_de"]
        == "em_lavagem"
    )


def test_desfazer_concluir_dentro_do_prazo(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio, consultar: Consultar
) -> None:
    lavando = _lavando(cliente)
    status(cliente, lavando["id"], "concluido")
    relogio.avancar(2)  # exatamente 2 minutos: ainda vale

    resposta = status(cliente, lavando["id"], "em_lavagem", status_atual="concluido")

    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert (corpo["status"], corpo["concluido_em"]) == ("em_lavagem", None)
    assert corpo["iniciado_em"] == lavando["iniciado_em"]  # a lavagem continua de onde estava
    ultimo = consultar(
        "SELECT * FROM atendimento_eventos WHERE atendimento_id = ? ORDER BY id DESC LIMIT 1",
        lavando["id"],
    )[0]
    assert (ultimo["status_de"], ultimo["status_para"]) == ("concluido", "em_lavagem")
    assert json.loads(ultimo["detalhe"]) == {"motivo": "conclusão desfeita"}


def test_desfazer_concluir_depois_de_2_minutos_da_409(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    lavando = _lavando(cliente)
    status(cliente, lavando["id"], "concluido")
    relogio.ir_para("2027-03-10 09:02:01")

    resposta = status(cliente, lavando["id"], "em_lavagem")

    assert resposta.status_code == 409
    assert erro(resposta) == "desfazer_indisponivel"
    assert "2 minutos" in resposta.json()["erro"]["mensagem"]


def test_desfazer_concluir_depois_da_entrega_da_409(
    cliente: TestClient, pessoas: dict[str, int], banco_temporario: Path
) -> None:
    lavando = _lavando(cliente)
    status(cliente, lavando["id"], "concluido")
    # A entrega entra no PR 9; aqui é simulada direto no banco.
    con = sqlite3.connect(banco_temporario)
    with con:
        con.execute(
            "UPDATE atendimentos SET status = 'entregue', entregue_em = concluido_em, "
            "forma_pagamento = 'pix' WHERE id = ?",
            (lavando["id"],),
        )
    con.close()

    resposta = status(cliente, lavando["id"], "em_lavagem")

    assert resposta.status_code == 409
    assert erro(resposta) == "desfazer_indisponivel"
    assert "entregue" in resposta.json()["erro"]["mensagem"]


# --- Permissões ----------------------------------------------------------------------------


def test_cliente_recebe_403_nas_rotas_de_operador(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    """Mesmo no próprio pedido em lavagem, concluir é ação da equipe."""
    pedido = (
        como(cliente, "ana")
        .post(
            f"{API}/atendimentos",
            json={
                "servico_id": 1,
                "data": "2027-03-10",
                "horario": "10:00",
                "placa": "ABC1D23",
                "modelo": "Gol",
            },
        )
        .json()
    )
    op = como(cliente, "operador")
    status(op, pedido["id"], "aguardando")
    iniciar(op)
    ana = como(cliente, "ana")

    respostas = [
        iniciar(ana),
        status(ana, pedido["id"], "concluido"),
        status(ana, pedido["id"], "cancelado"),
        ana.get(f"{API}/atendimentos", params={"placa": "CCC"}),
    ]

    assert [(r.status_code, erro(r)) for r in respostas] == [(403, "sem_permissao")] * 2 + [
        (409, "transicao_invalida"),  # cliente cancela, mas só em agendado
        (403, "sem_permissao"),
    ]


def test_cliente_nao_ve_atendimento_dos_outros_ao_desfazer(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    """O id de outro cliente dá 404 (não revela que existe), antes de olhar a transição."""
    lavando = _lavando(cliente)

    resposta = status(como(cliente, "ana"), lavando["id"], "em_lavagem")

    assert resposta.status_code == 404


# --- Busca por placa ---------------------------------------------------------------------


def test_busca_por_parte_da_placa_so_nos_de_hoje(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    ana = como(cliente, "ana")
    ana.post(
        f"{API}/atendimentos",
        json={
            "servico_id": 1,
            "data": "2027-03-11",
            "horario": "10:00",
            "placa": "ABC9Z99",
            "modelo": "Gol",
        },
    )  # amanhã: fora da busca
    op = como(cliente, "operador")
    no_balcao(op, "Carlos", "ABC1D23")
    no_balcao(op, "Dora", "XYZ1234")

    def buscar(texto: str) -> list[str]:
        resposta = op.get(f"{API}/atendimentos", params={"placa": texto})
        assert resposta.status_code == 200, resposta.text
        return [a["placa"] for a in resposta.json()["itens"]]

    assert buscar("abc") == ["ABC1D23"]
    assert buscar("c-1d") == ["ABC1D23"]
    assert buscar(" 1 d 2 ") == ["ABC1D23"]
    assert buscar("1") == ["ABC1D23", "XYZ1234"]
    assert buscar("QQQ") == []


def test_busca_sem_letra_nem_numero_da_422(cliente: TestClient, pessoas: dict[str, int]) -> None:
    resposta = como(cliente, "operador").get(f"{API}/atendimentos", params={"placa": "-%_ "})

    assert resposta.status_code == 422
    assert resposta.json()["erro"]["detalhes"][0]["campo"] == "query.placa"


# --- Desfazer o "Iniciar lavagem" --------------------------------------------------------


def test_desfazer_iniciar_volta_para_a_fila_na_mesma_posicao(
    cliente: TestClient,
    pessoas: dict[str, int],
    relogio: Relogio,
    ja_veio: Callable[..., None],
    consultar: Consultar,
) -> None:
    op = como(cliente, "operador")
    montar_fila(op, relogio, ja_veio)
    ordem_antes = [i["atendimento"]["id"] for i in op.get(f"{API}/fila").json()["ordem"]]
    iniciado = iniciar(op).json()
    relogio.avancar(2)  # exatamente 2 minutos: ainda vale

    resposta = status(op, iniciado["id"], "aguardando", status_atual="em_lavagem")

    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert (corpo["status"], corpo["iniciado_em"]) == ("aguardando", None)
    assert corpo["chegada_em"] == iniciado["chegada_em"]
    # A sequência de novos do dia não conta o início desfeito: a ordem volta a ser a mesma.
    assert [i["atendimento"]["id"] for i in op.get(f"{API}/fila").json()["ordem"]] == ordem_antes
    ultimo = consultar(
        "SELECT * FROM atendimento_eventos WHERE atendimento_id = ? ORDER BY id DESC LIMIT 1",
        iniciado["id"],
    )[0]
    assert (ultimo["status_de"], ultimo["status_para"]) == ("em_lavagem", "aguardando")
    assert json.loads(ultimo["detalhe"]) == {"motivo": "início desfeito"}


def test_desfazer_iniciar_depois_de_2_minutos_da_409(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    lavando = _lavando(cliente)
    relogio.ir_para("2027-03-10 09:02:01")

    resposta = status(cliente, lavando["id"], "aguardando")

    assert resposta.status_code == 409
    assert erro(resposta) == "desfazer_indisponivel"
    assert "2 minutos" in resposta.json()["erro"]["mensagem"]


def test_cliente_nao_desfaz_o_inicio(cliente: TestClient, pessoas: dict[str, int]) -> None:
    pedido = (
        como(cliente, "ana")
        .post(
            f"{API}/atendimentos",
            json={
                "servico_id": 1,
                "data": "2027-03-10",
                "horario": "10:00",
                "placa": "ABC1D23",
                "modelo": "Gol",
            },
        )
        .json()
    )
    op = como(cliente, "operador")
    status(op, pedido["id"], "aguardando")
    iniciar(op)

    resposta = status(como(cliente, "ana"), pedido["id"], "aguardando")

    assert resposta.status_code == 403


# --- Iniciar o carro certo: atendimento_id_esperado ----------------------------------------


def iniciar_esperando(http: TestClient, atendimento_id: int) -> Any:
    return http.post(f"{API}/fila/proximo", json={"atendimento_id_esperado": atendimento_id})


def test_id_esperado_certo_inicia(cliente: TestClient, pessoas: dict[str, int]) -> None:
    op = como(cliente, "operador")
    primeiro = no_balcao(op, "Primeiro", "PPP1111")
    no_balcao(op, "Segundo", "SSS2222")

    resposta = iniciar_esperando(op, primeiro["id"])

    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["id"] == primeiro["id"]
    assert resposta.json()["status"] == "em_lavagem"


def test_id_esperado_diferente_da_409_e_nao_muda_nada(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    op = como(cliente, "operador")
    no_balcao(op, "Primeiro", "PPP1111")
    segundo = no_balcao(op, "Segundo", "SSS2222")
    antes = op.get(f"{API}/fila").json()

    resposta = iniciar_esperando(op, segundo["id"])

    assert resposta.status_code == 409
    assert erro(resposta) == "status_mudou"
    assert resposta.json()["erro"]["mensagem"] == "A fila mudou. Confira o próximo antes de iniciar"
    assert op.get(f"{API}/fila").json() == antes
    assert consultar("SELECT 1 FROM atendimento_eventos WHERE status_para = 'em_lavagem'") == []
    assert consultar("SELECT 1 FROM mensagens_bot") == []


def test_corrida_dois_operadores_viram_o_mesmo_proximo_so_um_inicia(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    """Os dois veem "Primeiro" e tocam juntos com vaga sobrando: sem o id esperado, o segundo
    iniciaria o "Segundo" sem ter visto. Com ele, o segundo recebe 409 e nada muda."""
    op = como(cliente, "operador")
    primeiro = no_balcao(op, "Primeiro", "PPP1111")
    segundo = no_balcao(op, "Segundo", "SSS2222")
    app = cliente.app
    um, outro = TestClient(app), TestClient(app)
    como(um, "operador")
    como(outro, "admin")
    largada = threading.Barrier(2)

    def tentar(http: TestClient) -> tuple[int, str]:
        largada.wait()
        r = iniciar_esperando(http, primeiro["id"])
        return r.status_code, r.json().get("erro", {}).get("codigo", "")

    with ThreadPoolExecutor(max_workers=2) as grupo:
        resultados = sorted(grupo.map(tentar, [um, outro]))

    assert resultados == [(200, ""), (409, "status_mudou")]
    iniciados = consultar(
        "SELECT atendimento_id FROM atendimento_eventos WHERE status_para = 'em_lavagem'"
    )
    assert [linha["atendimento_id"] for linha in iniciados] == [primeiro["id"]]
    fila = op.get(f"{API}/fila").json()
    assert [i["atendimento"]["id"] for i in fila["ordem"]] == [segundo["id"]]


# --- O N configurado pelo admin ------------------------------------------------------------


@pytest.mark.parametrize(
    ("n", "esperada"),
    [
        (1, ["Novo1", "Antigo1", "Novo2", "Antigo2", "Novo3"]),
        (3, ["Novo1", "Novo2", "Novo3", "Antigo1", "Antigo2"]),
    ],
)
def test_fila_segue_o_n_salvo_pelo_admin(
    cliente: TestClient,
    pessoas: dict[str, int],
    relogio: Relogio,
    ja_veio: Callable[..., None],
    n: int,
    esperada: list[str],
) -> None:
    montar_fila(como(cliente, "operador"), relogio, ja_veio)
    assert (
        como(cliente, "admin").patch(f"{API}/configuracoes", json={"prioridade_n": n}).status_code
        == 200
    )

    op = como(cliente, "operador")
    corpo = op.get(f"{API}/fila").json()
    assert corpo["prioridade_n"] == n
    assert [i["atendimento"]["nome_cliente"] for i in corpo["ordem"]] == esperada
    # E o "Iniciar lavagem" segue a mesma ordem.
    assert iniciar(op).json()["nome_cliente"] == esperada[0]
    assert iniciar(op).json()["nome_cliente"] == esperada[1]
