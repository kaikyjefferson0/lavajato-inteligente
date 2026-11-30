"""Entrega do veículo (concluido → entregue) e a mensagem de agradecimento (seção 13).

Todo teste usa o relógio fixo (`relogio`): quarta, 10/03/2027, 09:00 em Recife (12:00 UTC).
Serviço 1 = Lavagem simples (R$ 30,00, 30 min). Os textos são os de `TEXTOS_DE_TESTE`.
"""

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import criar_app
from app.modulos.mensagens import servico as mensagens
from app.modulos.mensagens.textos import VARIAVEIS_DA_ENTREGA, ErroMensagensBot
from tests.conftest import TEXTOS_DE_TESTE, Relogio, entrar

API = "/api/v1"
Consultar = Callable[..., list[sqlite3.Row]]

AGRADECIMENTO = (
    "Olá, Ana Souza! 🚗✨\nSeu Onix (ABC1D23) está pronto e já foi entregue.\n\n"
    "Lavagem realizada: Lavagem simples\nChegada: 10/03/2027 - 09:00\n"
    "Entrega: 10/03/2027 - 09:45\n\nObrigado pela preferência e volte sempre!"
)


@pytest.fixture
def pessoas(
    cliente: TestClient, novo_usuario: Callable[..., int], relogio: Relogio
) -> dict[str, int]:
    return {
        "ana": novo_usuario("cliente", email="ana@exemplo.com", nome="Ana Souza"),
        "operador": novo_usuario("operador", email="operador@exemplo.com"),
        "admin": novo_usuario("admin", email="admin@exemplo.com"),
    }


def como(http: TestClient, quem: str) -> TestClient:
    entrar(http, f"{quem}@exemplo.com")
    return http


def erro(resposta: Any) -> str:
    return resposta.json()["erro"]["codigo"]


def status(http: TestClient, atendimento_id: int, novo: str, **extra: Any) -> Any:
    return http.patch(f"{API}/atendimentos/{atendimento_id}/status", json={"status": novo, **extra})


def entregar(http: TestClient, atendimento_id: int, forma: str = "pix") -> Any:
    return status(http, atendimento_id, "entregue", forma_pagamento=forma)


def mensagens_da_ana(http: TestClient) -> list[dict[str, Any]]:
    resposta = como(http, "ana").get(f"{API}/mensagens")
    assert resposta.status_code == 200, resposta.text
    return resposta.json()["itens"]


def ana_pronta(http: TestClient, relogio: Relogio) -> int:
    """Ana agenda 09:30 e chega às 09:00; lava das 09:00 às 09:30. Termina como operador, 09:45."""
    resposta = como(http, "ana").post(
        f"{API}/atendimentos",
        json={
            "servico_id": 1,
            "data": "2027-03-10",
            "horario": "09:30",
            "placa": "ABC1D23",
            "modelo": "Onix",
        },
    )
    assert resposta.status_code == 201, resposta.text
    atendimento_id = resposta.json()["id"]
    op = como(http, "operador")
    assert status(op, atendimento_id, "aguardando").status_code == 200
    assert op.post(f"{API}/fila/proximo", json={}).status_code == 200
    relogio.avancar(30)
    assert status(op, atendimento_id, "concluido").status_code == 200
    relogio.avancar(15)
    return atendimento_id


def balcao_pronto(http: TestClient, relogio: Relogio) -> int:
    """Caio chega no balcão às 09:00 e fica pronto às 09:30. Termina como operador, 09:45."""
    op = como(http, "operador")
    resposta = op.post(
        f"{API}/atendimentos",
        json={"nome": "Caio", "placa": "XYZ9A88", "modelo": "Uno", "servico_id": 1},
    )
    assert resposta.status_code == 201, resposta.text
    atendimento_id = resposta.json()["id"]
    assert op.post(f"{API}/fila/proximo", json={}).status_code == 200
    relogio.avancar(30)
    assert status(op, atendimento_id, "concluido").status_code == 200
    relogio.avancar(15)
    return atendimento_id


# --- Entregar ------------------------------------------------------------------------------


@pytest.mark.parametrize("forma", ["pix", "dinheiro", "debito", "credito"])
def test_entregar_com_cada_forma_de_pagamento(
    cliente: TestClient,
    pessoas: dict[str, int],
    relogio: Relogio,
    consultar: Consultar,
    forma: str,
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)

    resposta = entregar(cliente, atendimento_id, forma)

    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert corpo["status"] == "entregue"
    assert corpo["entregue_em"] == "2027-03-10T12:45:00+00:00"
    assert corpo["forma_pagamento"] == forma
    assert corpo["mensagem_entrega"] is None  # cliente com conta: a mensagem vai para o chat
    [evento] = consultar(
        "SELECT usuario_id, detalhe FROM atendimento_eventos WHERE status_para = 'entregue'"
    )
    assert evento["usuario_id"] == pessoas["operador"]
    assert json.loads(evento["detalhe"]) == {"forma_pagamento": forma}


def test_admin_tambem_entrega(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)

    resposta = entregar(como(cliente, "admin"), atendimento_id, "dinheiro")

    assert resposta.status_code == 200
    assert resposta.json()["preco_centavos"] == 3000


def test_entregar_sem_forma_de_pagamento_da_422_e_nao_muda_nada(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio, consultar: Consultar
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)

    resposta = status(cliente, atendimento_id, "entregue")

    assert resposta.status_code == 422
    assert erro(resposta) == "pagamento_obrigatorio"
    assert resposta.json()["erro"]["detalhes"][0]["campo"] == "body.forma_pagamento"
    [linha] = consultar("SELECT status, entregue_em FROM atendimentos")
    assert (linha["status"], linha["entregue_em"]) == ("concluido", None)


def test_forma_de_pagamento_desconhecida_da_422(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)

    resposta = entregar(cliente, atendimento_id, "boleto")

    assert resposta.status_code == 422
    assert erro(resposta) == "dados_invalidos"


def test_entregar_fora_de_ordem_da_409(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    op = como(cliente, "operador")
    resposta = op.post(
        f"{API}/atendimentos",
        json={"nome": "Caio", "placa": "XYZ9A88", "modelo": "Uno", "servico_id": 1},
    )
    atendimento_id = resposta.json()["id"]

    # Na fila (aguardando) e lavando: ainda não está pronto.
    assert erro(entregar(op, atendimento_id)) == "transicao_invalida"
    op.post(f"{API}/fila/proximo", json={})
    lavando = entregar(op, atendimento_id)
    assert lavando.status_code == 409
    assert erro(lavando) == "transicao_invalida"
    assert lavando.json()["erro"]["mensagem"] == "Só dá para entregar um carro que está pronto"


def test_entregar_duas_vezes_da_409(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)
    entregar(cliente, atendimento_id)

    assert erro(entregar(cliente, atendimento_id, "dinheiro")) == "transicao_invalida"
    # Com a tela velha (ainda mostrava "concluido"): outra pessoa já entregou.
    repetida = status(
        cliente, atendimento_id, "entregue", forma_pagamento="dinheiro", status_atual="concluido"
    )
    assert erro(repetida) == "status_mudou"


def test_cliente_nao_entrega_403(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)

    for corpo in ({"forma_pagamento": "pix"}, {}):
        resposta = status(como(cliente, "ana"), atendimento_id, "entregue", **corpo)
        assert resposta.status_code == 403, corpo
        assert erro(resposta) == "sem_permissao"


# --- Desfazer a entrega --------------------------------------------------------------------


def test_desfazer_a_entrega_dentro_do_prazo(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio, consultar: Consultar
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)
    entregar(cliente, atendimento_id)
    relogio.avancar(2)  # exatamente no limite ainda vale

    resposta = status(cliente, atendimento_id, "concluido")

    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert (corpo["status"], corpo["entregue_em"], corpo["forma_pagamento"]) == (
        "concluido",
        None,
        None,
    )
    assert corpo["concluido_em"] == "2027-03-10T12:30:00+00:00"  # a conclusão continua a mesma
    [evento] = consultar("SELECT detalhe FROM atendimento_eventos WHERE status_de = 'entregue'")
    assert json.loads(evento["detalhe"]) == {"motivo": "entrega desfeita", "forma_pagamento": "pix"}


def test_desfazer_a_entrega_fora_do_prazo_da_409(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)
    entregar(cliente, atendimento_id)
    relogio.avancar(3)

    resposta = status(cliente, atendimento_id, "concluido")

    assert resposta.status_code == 409
    assert erro(resposta) == "desfazer_indisponivel"
    assert "2 minutos" in resposta.json()["erro"]["mensagem"]


def test_desfazer_a_entrega_depois_de_o_cliente_agendar_de_novo_da_409(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)
    entregar(cliente, atendimento_id)
    novo = como(cliente, "ana").post(
        f"{API}/atendimentos",
        json={
            "servico_id": 1,
            "data": "2027-03-10",
            "horario": "11:00",
            "placa": "ABC1D23",
            "modelo": "Onix",
        },
    )
    assert novo.status_code == 201, novo.text

    resposta = status(como(cliente, "operador"), atendimento_id, "concluido")

    assert resposta.status_code == 409
    assert erro(resposta) == "desfazer_indisponivel"


def test_cliente_nao_desfaz_a_entrega(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)
    entregar(cliente, atendimento_id)

    assert status(como(cliente, "ana"), atendimento_id, "concluido").status_code == 403


# --- Prontos de qualquer dia ---------------------------------------------------------------


def test_prontos_de_dias_anteriores_continuam_na_lista_com_o_valor(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)
    relogio.ir_para("2027-03-12 08:00")  # dois dias depois

    corpo = como(cliente, "operador").get(f"{API}/fila").json()

    [pronto] = corpo["concluidos"]
    assert pronto["id"] == atendimento_id
    assert pronto["concluido_em"] == "2027-03-10T12:30:00+00:00"
    assert pronto["valor_a_cobrar_centavos"] == 3000
    assert pronto["preco_centavos"] is None  # D16: o preço da lista continua escondido

    # Entregue, sai da lista.
    assert entregar(cliente, atendimento_id, "credito").status_code == 200
    assert como(cliente, "operador").get(f"{API}/fila").json()["concluidos"] == []


# --- Mensagem de agradecimento -------------------------------------------------------------


def test_entregar_gera_o_agradecimento_com_as_datas_de_recife(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio, consultar: Consultar
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)

    entregar(cliente, atendimento_id)

    *_, mensagem = mensagens_da_ana(cliente)
    assert mensagem["tipo"] == "entrega"
    assert mensagem["texto"] == AGRADECIMENTO
    assert (mensagem["pix"], mensagem["com_pix"]) == (None, False)
    [linha] = consultar("SELECT usuario_id, criado_em FROM mensagens_bot WHERE tipo = 'entrega'")
    assert (linha["usuario_id"], linha["criado_em"]) == (
        pessoas["ana"],
        "2027-03-10T12:45:00+00:00",
    )


def test_data_de_entrada_e_a_do_check_in_e_a_virada_do_dia_respeita_recife(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)
    # 23:30 em Recife já é 02:30 UTC do dia seguinte: a data mostrada é a de Recife.
    relogio.ir_para("2027-03-10 23:30")

    entregar(cliente, atendimento_id)

    texto = mensagens_da_ana(cliente)[-1]["texto"]
    assert "Chegada: 10/03/2027 - 09:00" in texto
    assert "Entrega: 10/03/2027 - 23:30" in texto


@pytest.mark.parametrize("forma", ["pix", "dinheiro", "debito", "credito"])
def test_agradecimento_nunca_tem_valor_pagamento_numero_cnpj_nem_permanencia(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio, forma: str
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)

    entregar(cliente, atendimento_id, forma)

    texto = mensagens_da_ana(cliente)[-1]["texto"]
    proibidos = [
        "R$",
        "30,00",
        "3000",
        "PIX",
        "Pix",
        "dinheiro",
        "Dinheiro",
        "débito",
        "Débito",
        "crédito",
        "Crédito",
        "CNPJ",
        "permanência",
        "Permanência",
        "45 min",
        f"#{atendimento_id}",
        f"nº {atendimento_id}",
    ]
    assert not [p for p in proibidos if p in texto], texto


def test_o_montador_da_entrega_so_recebe_as_6_variaveis() -> None:
    linha = {
        "nome_cliente": "Ana",
        "modelo": "Onix",
        "placa": "ABC1D23",
        "servico_nome": "Lavagem simples",
        "chegada_em": "2027-03-10T12:00:00+00:00",
        "entregue_em": "2027-03-10T12:45:00+00:00",
        "preco_centavos": 3000,
        "forma_pagamento": "pix",
        "id": 7,
    }

    valores = mensagens.valores_da_entrega(linha)

    assert set(valores) == VARIAVEIS_DA_ENTREGA
    assert valores["data_entrada"] == "10/03/2027 - 09:00"
    assert valores["data_saida"] == "10/03/2027 - 09:45"


def test_desfazer_a_entrega_retira_o_agradecimento(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)
    entregar(cliente, atendimento_id)

    status(como(cliente, "operador"), atendimento_id, "concluido")

    *_, retirada = mensagens_da_ana(cliente)
    assert (retirada["tipo"], retirada["retirada"], retirada["texto"]) == ("entrega", True, None)


def test_cliente_continua_vendo_o_chat_da_entrega_ate_agendar_de_novo(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    atendimento_id = ana_pronta(cliente, relogio)
    entregar(cliente, atendimento_id)

    tipos = [m["tipo"] for m in mensagens_da_ana(cliente)]
    assert tipos == ["iniciou", "concluiu", "entrega"]

    como(cliente, "ana").post(
        f"{API}/atendimentos",
        json={
            "servico_id": 1,
            "data": "2027-03-10",
            "horario": "11:00",
            "placa": "ABC1D23",
            "modelo": "Onix",
        },
    )
    assert mensagens_da_ana(cliente) == []  # o chat agora é o do novo pedido

    # Cancelado o novo, o último atendimento não é mais o entregue: o chat fica vazio.
    [novo] = [
        a
        for a in como(cliente, "ana").get(f"{API}/atendimentos").json()["itens"]
        if a["status"] == "agendado"
    ]
    status(cliente, novo["id"], "cancelado")
    assert mensagens_da_ana(cliente) == []


def test_balcao_recebe_o_texto_para_copiar_e_ninguem_ve_no_chat(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio, consultar: Consultar
) -> None:
    atendimento_id = balcao_pronto(cliente, relogio)

    resposta = entregar(cliente, atendimento_id, "dinheiro")

    assert resposta.status_code == 200
    texto = resposta.json()["mensagem_entrega"]
    assert texto.startswith("Olá, Caio! 🚗✨\nSeu Uno (XYZ9A88) está pronto e já foi entregue.")
    assert "Chegada: 10/03/2027 - 09:00" in texto  # o cadastro no balcão é a chegada
    assert "Entrega: 10/03/2027 - 09:45" in texto
    assert "dinheiro" not in texto.lower() and "R$" not in texto
    [linha] = consultar("SELECT usuario_id, texto FROM mensagens_bot WHERE tipo = 'entrega'")
    assert (linha["usuario_id"], linha["texto"]) == (None, texto)
    assert mensagens_da_ana(cliente) == []


# --- O arquivo de textos: variáveis por chave ----------------------------------------------


def _subir_com(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entrega: str) -> None:
    arquivo = tmp_path / "textos.json"
    arquivo.write_text(
        json.dumps({**TEXTOS_DE_TESTE, "entrega": entrega}, ensure_ascii=False), encoding="utf-8"
    )
    monkeypatch.setattr(settings, "MENSAGENS_BOT", arquivo)
    with TestClient(criar_app()):
        pass


@pytest.mark.parametrize("variavel", ["valor", "pix", "previsao"])
def test_variavel_proibida_na_entrega_impede_a_api_de_subir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variavel: str
) -> None:
    with pytest.raises(ErroMensagensBot) as falha:
        _subir_com(tmp_path, monkeypatch, f"Obrigado, {{nome}}! {{{variavel}}}")

    mensagem = str(falha.value)
    assert f"'entrega' não pode usar {{{variavel}}}" in mensagem
    assert "não fala de valor, PIX nem previsão" in mensagem
    assert "{data_entrada}" in mensagem  # diz quais valem
    assert "textos.json" in mensagem


def test_datas_da_entrega_nao_valem_nas_outras_chaves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    arquivo = tmp_path / "textos.json"
    arquivo.write_text(
        json.dumps({**TEXTOS_DE_TESTE, "concluiu": "Pronto desde {data_saida}"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(settings, "MENSAGENS_BOT", arquivo)

    with (
        pytest.raises(ErroMensagensBot, match=r"'concluiu' não pode usar \{data_saida\}"),
        TestClient(criar_app()),
    ):
        pass


def test_entrega_com_as_6_variaveis_sobe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _subir_com(
        tmp_path,
        monkeypatch,
        "{nome} {modelo} {placa} {tipo_lavagem} {data_entrada} {data_saida}",
    )
