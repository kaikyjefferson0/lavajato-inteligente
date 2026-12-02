"""Tempo previsto (seção 8): PATCH /configuracoes, PATCH /servicos/{id} e a previsão em GET /fila.

Todo teste usa o relógio fixo (`relogio`): quarta, 10/03/2027, 09:00 em Recife (12:00 UTC).
Serviços de exemplo: 1 = Lavagem simples (30 min), 2 = Lavagem completa (60), 3 = com cera (90).
"""

import sqlite3
from collections.abc import Callable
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
def no_banco(banco_temporario: Path) -> Callable[..., None]:
    """Escreve direto no banco (simula o que o painel do admin ainda vai fazer)."""

    def _executar(sql: str, *parametros: object) -> None:
        con = sqlite3.connect(banco_temporario)
        try:
            with con:
                con.execute(sql, parametros)
        finally:
            con.close()

    return _executar


def como(http: TestClient, quem: str) -> TestClient:
    entrar(http, f"{quem}@exemplo.com")
    return http


def erro(resposta: Any) -> dict[str, Any]:
    return resposta.json()["erro"]


def configurar(http: TestClient, **corpo: Any) -> Any:
    return http.patch(f"{API}/configuracoes", json=corpo)


def no_balcao(http: TestClient, nome: str, placa: str, servico_id: int = 1) -> int:
    resposta = http.post(
        f"{API}/atendimentos",
        json={"nome": nome, "placa": placa, "modelo": "Uno", "servico_id": servico_id},
    )
    assert resposta.status_code == 201, resposta.text
    return resposta.json()["id"]


def historico(consultar: Consultar) -> list[tuple[Any, ...]]:
    return [
        (h["chave"], h["valor_anterior"], h["valor_novo"], h["usuario_id"], h["motivo"])
        for h in consultar("SELECT * FROM configuracoes_historico ORDER BY id")
    ]


# --- PATCH /configuracoes -----------------------------------------------------------------


def test_ligar_com_tudo_preenchido_grava_o_historico(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar, relogio: Relogio
) -> None:
    admin = como(cliente, "admin")

    resposta = configurar(admin, previsao_ativa=True)

    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["previsao_ativa"] is True
    assert resposta.json()["pendencias_previsao"] == []
    assert historico(consultar) == [("previsao_ativa", "0", "1", pessoas["admin"], None)]
    quando = consultar("SELECT alterado_em FROM configuracoes_historico")[0]["alterado_em"]
    assert quando == "2027-03-10T12:00:00+00:00"


def test_cada_chave_alterada_vira_uma_linha_e_a_repetida_nenhuma(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    admin = como(cliente, "admin")

    assert configurar(admin, vagas=3, previsao_ativa=True).status_code == 200
    assert configurar(admin, vagas=3).status_code == 200  # não mudou: sem linha nova

    assert historico(consultar) == [
        ("vagas", "2", "3", pessoas["admin"], None),
        ("previsao_ativa", "0", "1", pessoas["admin"], None),
    ]
    assert admin.get(f"{API}/configuracoes").json()["vagas"] == 3


@pytest.mark.parametrize("vagas", [0, 21, 1.5])
def test_vagas_fora_da_faixa(cliente: TestClient, pessoas: dict[str, int], vagas: Any) -> None:
    resposta = configurar(como(cliente, "admin"), vagas=vagas)

    assert resposta.status_code == 422
    assert erro(resposta)["codigo"] == "dados_invalidos"
    assert erro(resposta)["detalhes"][0]["campo"] == "body.vagas"


def test_chave_desconhecida_e_recusada(cliente: TestClient, pessoas: dict[str, int]) -> None:
    resposta = configurar(como(cliente, "admin"), tolerancia_min=30)

    assert resposta.status_code == 422
    assert erro(resposta)["codigo"] == "dados_invalidos"


def test_previsao_incompleta_lista_o_que_falta_e_nao_grava_nada(
    cliente: TestClient,
    pessoas: dict[str, int],
    no_banco: Callable[..., None],
    consultar: Consultar,
) -> None:
    no_banco("UPDATE servicos SET duracao_min = NULL WHERE id IN (2, 3)")
    no_banco("UPDATE servicos SET ativo = 0 WHERE id = 3")  # inativo sem tempo não conta
    admin = como(cliente, "admin")

    resposta = configurar(admin, vagas=4, previsao_ativa=True)

    assert resposta.status_code == 422
    assert erro(resposta)["codigo"] == "previsao_incompleta"
    assert erro(resposta)["detalhes"] == [
        {"campo": "servicos.2.duracao_min", "mensagem": "Informe o tempo da Lavagem completa"}
    ]
    assert historico(consultar) == []  # nem as vagas: a transação inteira volta
    lido = admin.get(f"{API}/configuracoes").json()
    assert (lido["vagas"], lido["previsao_ativa"]) == (2, False)
    assert lido["pendencias_previsao"] == erro(resposta)["detalhes"]


def test_desligar_nao_exige_nada(
    cliente: TestClient,
    pessoas: dict[str, int],
    no_banco: Callable[..., None],
    consultar: Consultar,
) -> None:
    admin = como(cliente, "admin")
    configurar(admin, previsao_ativa=True)
    no_banco("UPDATE servicos SET duracao_min = NULL WHERE id = 2")

    resposta = configurar(admin, previsao_ativa=False)

    assert resposta.status_code == 200
    assert resposta.json()["previsao_ativa"] is False
    assert historico(consultar)[-1] == ("previsao_ativa", "1", "0", pessoas["admin"], None)


@pytest.mark.parametrize("papel", ["operador", "ana"])
def test_rotas_de_admin_dao_403(cliente: TestClient, pessoas: dict[str, int], papel: str) -> None:
    http = como(cliente, papel)

    for resposta in (
        configurar(http, previsao_ativa=True),
        http.patch(f"{API}/servicos/1", json={"duracao_min": 40}),
    ):
        assert resposta.status_code == 403
        assert erro(resposta)["codigo"] == "sem_permissao"


def test_operador_e_cliente_nao_veem_as_pendencias(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    for papel in ("operador", "ana"):
        assert "pendencias_previsao" not in como(cliente, papel).get(f"{API}/configuracoes").json()


# --- Desligamento automático ---------------------------------------------------------------


def test_desliga_sozinha_quando_a_configuracao_fica_incompleta(
    cliente: TestClient,
    pessoas: dict[str, int],
    no_banco: Callable[..., None],
    consultar: Consultar,
    relogio: Relogio,
) -> None:
    admin = como(cliente, "admin")
    configurar(admin, previsao_ativa=True)
    # O admin ativa um tipo novo sem tempo (no painel do admin, PR 10).
    no_banco(
        "INSERT INTO servicos (nome, preco_centavos, duracao_min, ativo, ordem, criado_em, "
        "atualizado_em) VALUES ('Higienização', 12000, NULL, 1, 4, ?, ?)",
        "2027-03-10T12:00:00+00:00",
        "2027-03-10T12:00:00+00:00",
    )
    relogio.avancar(5)

    fila = como(cliente, "operador").get(f"{API}/fila").json()

    assert fila["previsao_ativa"] is False
    assert historico(consultar)[-1] == (
        "previsao_ativa",
        "1",
        "0",
        None,
        "desligada automaticamente",
    )
    quando = consultar("SELECT alterado_em FROM configuracoes_historico ORDER BY id DESC")[0]
    assert quando["alterado_em"] == "2027-03-10T12:05:00+00:00"
    # Só desliga uma vez: a leitura seguinte não grava outra linha.
    lido = como(cliente, "admin").get(f"{API}/configuracoes").json()
    assert lido["previsao_ativa"] is False
    assert lido["pendencias_previsao"] == [
        {"campo": "servicos.4.duracao_min", "mensagem": "Informe o tempo da Higienização"}
    ]
    assert len(historico(consultar)) == 2


def test_desliga_sozinha_tambem_depois_de_uma_escrita(
    cliente: TestClient,
    pessoas: dict[str, int],
    no_banco: Callable[..., None],
    consultar: Consultar,
) -> None:
    admin = como(cliente, "admin")
    configurar(admin, previsao_ativa=True)
    no_banco("UPDATE servicos SET duracao_min = NULL WHERE id = 3")

    resposta = admin.patch(f"{API}/servicos/1", json={"duracao_min": 40})

    assert resposta.status_code == 200
    assert historico(consultar)[-1][3:] == (None, "desligada automaticamente")


# --- PATCH /servicos/{id} ------------------------------------------------------------------


def test_admin_muda_o_tempo_e_completa_a_previsao(
    cliente: TestClient, pessoas: dict[str, int], no_banco: Callable[..., None]
) -> None:
    no_banco("UPDATE servicos SET duracao_min = NULL WHERE id = 2")
    admin = como(cliente, "admin")
    assert configurar(admin, previsao_ativa=True).status_code == 422

    resposta = admin.patch(f"{API}/servicos/2", json={"duracao_min": 75})

    assert resposta.status_code == 200
    assert resposta.json()["duracao_min"] == 75
    assert resposta.json()["preco_centavos"] == 5000  # preço não muda por aqui
    assert configurar(admin, previsao_ativa=True).status_code == 200


@pytest.mark.parametrize("minutos", [4, 241, None])
def test_tempo_fora_da_faixa(cliente: TestClient, pessoas: dict[str, int], minutos: Any) -> None:
    resposta = como(cliente, "admin").patch(f"{API}/servicos/1", json={"duracao_min": minutos})

    assert resposta.status_code == 422
    assert erro(resposta)["detalhes"][0]["campo"] == "body.duracao_min"


def test_preco_e_ativo_nao_mudam_por_esta_rota(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    resposta = como(cliente, "admin").patch(
        f"{API}/servicos/1", json={"duracao_min": 30, "preco_centavos": 1}
    )

    assert resposta.status_code == 422


def test_tipo_inexistente_da_404(cliente: TestClient, pessoas: dict[str, int]) -> None:
    resposta = como(cliente, "admin").patch(f"{API}/servicos/99", json={"duracao_min": 30})

    assert resposta.status_code == 404
    assert erro(resposta)["codigo"] == "nao_encontrado"


# --- GET /fila com a previsão ---------------------------------------------------------------


def _previsoes(fila: dict[str, Any]) -> dict[str, Any]:
    return {
        "fila": [
            (i["atendimento"]["nome_cliente"], i["previsto"], i["atrasado"]) for i in fila["ordem"]
        ],
        "lavando": [(a["nome_cliente"], a["previsto"], a["atrasado"]) for a in fila["em_lavagem"]],
    }


def test_equipe_ve_a_previsao_de_cada_carro_e_ela_se_recalcula(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    configurar(como(cliente, "admin"), previsao_ativa=True)
    op = como(cliente, "operador")
    for nome, placa in [("Alfa", "AAA1111"), ("Beto", "BBB2222"), ("Caio", "CCC3333")]:
        no_balcao(op, nome, placa)  # 30 min cada, todos novos: ordem de chegada
        relogio.avancar(1)
    relogio.ir_para("2027-03-10 09:02")

    # 2 vagas livres às 09:02: Alfa e Beto começam já (→ 09:32 ↑ 09:35); Caio espera a
    # primeira vaga liberar, às 09:32 (→ 10:02 ↑ 10:05). UTC = Recife + 3 h.
    assert _previsoes(op.get(f"{API}/fila").json()) == {
        "fila": [
            ("Alfa", "2027-03-10T12:35:00+00:00", False),
            ("Beto", "2027-03-10T12:35:00+00:00", False),
            ("Caio", "2027-03-10T13:05:00+00:00", False),
        ],
        "lavando": [],
    }

    assert op.post(f"{API}/fila/proximo", json={}).status_code == 200
    relogio.avancar(10)  # 09:12: Alfa lava há 10 min, faltam 20

    # Vagas: a de Alfa libera às 09:32, a outra está livre (09:12). Beto 09:12 → 09:42 ↑ 09:45;
    # Caio 09:32 → 10:02 ↑ 10:05.
    assert _previsoes(op.get(f"{API}/fila").json()) == {
        "fila": [
            ("Beto", "2027-03-10T12:45:00+00:00", False),
            ("Caio", "2027-03-10T13:05:00+00:00", False),
        ],
        "lavando": [("Alfa", "2027-03-10T12:35:00+00:00", False)],
    }

    relogio.avancar(30)  # 09:42: Alfa passou do tempo (09:32)

    corpo = op.get(f"{API}/fila").json()
    assert _previsoes(corpo) == {
        "fila": [
            # Alfa atrasado ocupa a vaga até agora + 5 (09:47); a outra está livre (09:42).
            ("Beto", "2027-03-10T13:15:00+00:00", False),  # 09:42 → 10:12 ↑ 10:15
            ("Caio", "2027-03-10T13:20:00+00:00", False),  # 09:47 → 10:17 ↑ 10:20
        ],
        "lavando": [("Alfa", None, True)],  # atrasado: sem horário no passado
    }
    assert corpo["previsao_ativa"] is True


def test_com_a_previsao_desligada_os_campos_vem_nulos(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    op = como(cliente, "operador")
    no_balcao(op, "Alfa", "AAA1111")
    no_balcao(op, "Beto", "BBB2222")
    op.post(f"{API}/fila/proximo", json={})

    corpo = op.get(f"{API}/fila").json()

    assert corpo["previsao_ativa"] is False
    assert _previsoes(corpo) == {"fila": [("Beto", None, None)], "lavando": [("Alfa", None, None)]}


def test_cliente_ve_so_a_propria_previsao(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    configurar(como(cliente, "admin"), previsao_ativa=True)
    op = como(cliente, "operador")
    no_balcao(op, "Outro Cliente", "OUT1111")  # 09:00, 30 min
    ana = como(cliente, "ana")
    pedido = ana.post(
        f"{API}/atendimentos",
        json={
            "servico_id": 2,  # 60 min
            "data": "2027-03-10",
            "horario": "10:00",
            "placa": "ABC1D23",
            "modelo": "Gol",
        },
    ).json()
    assert ana.get(f"{API}/fila").json()["meu"]["previsto"] is None  # agendado: sem previsão
    relogio.avancar(1)
    op = como(cliente, "operador")
    assert (
        op.patch(
            f"{API}/atendimentos/{pedido['id']}/status", json={"status": "aguardando"}
        ).status_code
        == 200
    )

    resposta = como(cliente, "ana").get(f"{API}/fila")

    # 2ª da fila, 2 vagas livres: começa já, às 09:01, + 60 → 10:01 ↑ 10:05 (64 min).
    assert resposta.json() == {
        "visao": "cliente",
        "meu": {
            "atendimento_id": pedido["id"],
            "status": "aguardando",
            "posicao": 2,
            "previsto": "2027-03-10T13:05:00+00:00",
            "minutos_restantes": 64,
            "atrasado": False,
        },
        "previsao_ativa": True,
    }
    assert "Outro Cliente" not in resposta.text and "OUT1111" not in resposta.text

    op = como(cliente, "operador")
    op.post(f"{API}/fila/proximo", json={})  # Outro
    op.post(f"{API}/fila/proximo", json={})  # Ana, às 09:01
    relogio.avancar(20)
    lavando = como(cliente, "ana").get(f"{API}/fila").json()["meu"]
    # Termina às 10:01 ↑ 10:05; agora 09:21 → 44 min.
    assert (lavando["status"], lavando["previsto"], lavando["minutos_restantes"]) == (
        "em_lavagem",
        "2027-03-10T13:05:00+00:00",
        44,
    )
    assert lavando["atrasado"] is False

    relogio.avancar(60)
    atrasada = como(cliente, "ana").get(f"{API}/fila").json()["meu"]
    assert (atrasada["previsto"], atrasada["minutos_restantes"], atrasada["atrasado"]) == (
        None,
        None,
        True,
    )


def test_sem_tempo_em_algum_carro_ninguem_recebe_previsao(
    cliente: TestClient,
    pessoas: dict[str, int],
    relogio: Relogio,
    no_banco: Callable[..., None],
) -> None:
    """Um tipo inativo sem tempo não impede ligar, mas o carro dele na fila não tem duração:
    um horário calculado sem ele estaria errado para quem está atrás."""
    configurar(como(cliente, "admin"), previsao_ativa=True)
    op = como(cliente, "operador")
    id_a = no_balcao(op, "Alfa", "AAA1111")
    no_balcao(op, "Beto", "BBB2222")
    no_banco("UPDATE servicos SET duracao_min = NULL, ativo = 0 WHERE id = 1")
    no_banco("UPDATE atendimentos SET duracao_min = NULL WHERE id = ?", id_a)

    corpo = op.get(f"{API}/fila").json()

    assert corpo["previsao_ativa"] is True
    assert _previsoes(corpo)["fila"] == [("Alfa", None, None), ("Beto", None, None)]


# --- PATCH /configuracoes com os tempos (uma chamada, uma transação) ----------------------------


def historico_dos_tipos(consultar: Consultar) -> list[tuple[Any, ...]]:
    return [
        (h["servico_id"], h["campo"], h["valor_anterior"], h["valor_novo"], h["usuario_id"])
        for h in consultar("SELECT * FROM servicos_historico ORDER BY id")
    ]


def test_salva_tempos_vagas_e_liga_numa_chamada_com_historico(
    cliente: TestClient,
    pessoas: dict[str, int],
    no_banco: Callable[..., None],
    consultar: Consultar,
) -> None:
    no_banco("UPDATE servicos SET duracao_min = NULL WHERE id = 2")
    admin = como(cliente, "admin")

    resposta = configurar(admin, vagas=3, previsao_ativa=True, duracoes={"1": 35, "2": 70, "3": 90})

    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["previsao_ativa"] is True  # o tempo enviado completou a pendência
    tempos = {s["id"]: s["duracao_min"] for s in consultar("SELECT id, duracao_min FROM servicos")}
    assert tempos == {1: 35, 2: 70, 3: 90}
    # O 3 não mudou (já era 90): sem linha.
    assert historico_dos_tipos(consultar) == [
        (1, "duracao_min", "30", "35", pessoas["admin"]),
        (2, "duracao_min", None, "70", pessoas["admin"]),
    ]
    assert historico(consultar) == [
        ("vagas", "2", "3", pessoas["admin"], None),
        ("previsao_ativa", "0", "1", pessoas["admin"], None),
    ]


@pytest.mark.parametrize(
    ("duracoes", "campo"),
    [
        ({"1": 40, "2": 3}, "body.duracoes.2"),  # fora da faixa
        ({"1": 40, "2": 241}, "body.duracoes.2"),
        ({"1": 40, "99": 30}, "body.duracoes.99"),  # tipo inexistente
    ],
)
def test_um_valor_invalido_e_nada_e_gravado(
    cliente: TestClient,
    pessoas: dict[str, int],
    consultar: Consultar,
    duracoes: dict[str, int],
    campo: str,
) -> None:
    admin = como(cliente, "admin")

    resposta = configurar(admin, vagas=4, previsao_ativa=True, duracoes=duracoes)

    assert resposta.status_code == 422
    assert erro(resposta)["codigo"] == "dados_invalidos"
    assert campo in [d["campo"] for d in erro(resposta)["detalhes"]]
    tempos = {s["id"]: s["duracao_min"] for s in consultar("SELECT id, duracao_min FROM servicos")}
    assert tempos == {1: 30, 2: 60, 3: 90}
    assert historico(consultar) == []
    assert historico_dos_tipos(consultar) == []


def test_previsao_incompleta_desfaz_tambem_os_tempos(
    cliente: TestClient,
    pessoas: dict[str, int],
    no_banco: Callable[..., None],
    consultar: Consultar,
) -> None:
    no_banco("UPDATE servicos SET duracao_min = NULL WHERE id IN (2, 3)")

    resposta = configurar(como(cliente, "admin"), previsao_ativa=True, duracoes={"1": 45, "2": 70})

    assert resposta.status_code == 422
    assert [d["campo"] for d in erro(resposta)["detalhes"]] == ["servicos.3.duracao_min"]
    assert consultar("SELECT duracao_min FROM servicos WHERE id = 1")[0]["duracao_min"] == 30
    assert historico_dos_tipos(consultar) == []


def test_patch_do_servico_tambem_grava_o_historico(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    admin = como(cliente, "admin")

    admin.patch(f"{API}/servicos/1", json={"duracao_min": 40})
    admin.patch(f"{API}/servicos/1", json={"duracao_min": 40})  # igual: sem linha nova

    assert historico_dos_tipos(consultar) == [(1, "duracao_min", "30", "40", pessoas["admin"])]


# --- prioridade_n (o N da fila, seção 7) -------------------------------------------------


def test_admin_muda_o_n_da_fila_com_historico(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    admin = como(cliente, "admin")

    resposta = configurar(admin, prioridade_n=3)
    assert configurar(admin, prioridade_n=3).status_code == 200  # mesmo valor: sem linha nova

    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["prioridade_n"] == 3
    assert historico(consultar) == [("prioridade_n", "2", "3", pessoas["admin"], None)]
    assert como(cliente, "operador").get(f"{API}/configuracoes").json()["prioridade_n"] == 3


@pytest.mark.parametrize("n", [0, 11, 2.5])
def test_n_fora_de_1_a_10_e_recusado(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar, n: Any
) -> None:
    resposta = configurar(como(cliente, "admin"), prioridade_n=n)

    assert resposta.status_code == 422
    assert erro(resposta)["codigo"] == "dados_invalidos"
    assert erro(resposta)["detalhes"][0]["campo"] == "body.prioridade_n"
    assert historico(consultar) == []


def test_n_invalido_desfaz_as_outras_chaves(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    resposta = configurar(como(cliente, "admin"), vagas=5, prioridade_n=11)

    assert resposta.status_code == 422
    assert historico(consultar) == []


@pytest.mark.parametrize("papel", ["operador", "ana"])
def test_so_o_admin_muda_o_n(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar, papel: str
) -> None:
    resposta = configurar(como(cliente, papel), prioridade_n=3)

    assert resposta.status_code == 403
    assert erro(resposta)["codigo"] == "sem_permissao"
    assert historico(consultar) == []
