"""Avisos por WhatsApp (seção 12): templates, outbox, envio, novas tentativas e configuração.

Relógio fixo (`relogio`): quarta, 10/03/2027, 09:00 em Recife. Serviço 1 = Lavagem simples.
Nenhum teste chama a Meta: a Cloud API usa a Meta falsa de `apoio_whatsapp`.
"""

import json
import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.modulos.configuracoes.pix import Pix
from app.modulos.notificacoes import templates
from app.modulos.notificacoes.provedores import MENSAGEM_CONTA_BLOQUEADA, ProvedorCloudApi
from app.modulos.notificacoes.telefone import para_whatsapp
from tests.apoio_whatsapp import (
    API,
    CELULAR_DA_ANA,
    TELEFONE_DA_ANA,
    WA_ID_SEM_O_9,
    ana_na_fila,
    como,
    criar_pessoas,
    iniciar,
    ligar_cloud_api,
    mudar_celular,
    mudar_status,
    resposta_erro,
    resposta_ok,
)
from tests.conftest import Relogio

Consultar = Callable[..., list[sqlite3.Row]]

ATENDIMENTO = {
    "nome_cliente": "Ana Souza Lima",
    "modelo": "Onix",
    "placa": "ABC1D23",
    "servico_nome": "Lavagem completa",
    "token_acompanhamento": "tokenDeTeste_1234567890",
}


@pytest.fixture
def ana(
    cliente: TestClient,
    novo_usuario: Callable[..., int],
    relogio: Relogio,
    banco_temporario: Path,
) -> TestClient:
    criar_pessoas(novo_usuario)
    mudar_celular(banco_temporario, "ana@exemplo.com", CELULAR_DA_ANA)
    return cliente


def notificacoes(consultar: Consultar) -> list[sqlite3.Row]:
    return consultar("SELECT * FROM notificacoes ORDER BY id")


def cadastrar_pix(http: TestClient) -> None:
    resposta = como(http, "admin").patch(
        f"{API}/configuracoes",
        json={"pix_tipo": "celular", "pix_chave": "(81) 98888-7777", "pix_nome": "Lava Jato Sol"},
    )
    assert resposta.status_code == 200, resposta.text


# --- Templates e telefone (regras puras) --------------------------------------------------


def test_payload_da_lavagem_iniciada_com_chave_pix() -> None:
    pix = Pix(chave="+5581988887777", tipo="celular", nome="Lava Jato Sol")
    params = templates.parametros("iniciou", ATENDIMENTO, pix=pix)

    corpo = templates.payload(TELEFONE_DA_ANA, "lavagem_iniciada", "pt_BR", params)

    assert corpo == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": TELEFONE_DA_ANA,
        "type": "template",
        "template": {
            "name": "lavagem_iniciada",
            "language": {"code": "pt_BR"},
            "components": [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": "Ana"},
                        {"type": "text", "text": "Onix (ABC1D23)"},
                        {"type": "text", "text": "Lavagem completa"},
                        {"type": "text", "text": "chave PIX (81) 98888-7777"},
                    ],
                },
                {
                    "type": "button",
                    "sub_type": "url",
                    "index": "0",
                    "parameters": [{"type": "text", "text": "tokenDeTeste_1234567890"}],
                },
            ],
        },
    }


def test_payload_da_lavagem_iniciada_sem_chave_pix_manda_pagar_no_balcao() -> None:
    params = templates.parametros("iniciou", ATENDIMENTO, pix=None)

    assert params["corpo"][3] == "é só pagar na retirada, no balcão"
    assert all(texto for texto in params["corpo"])  # a Meta recusa parâmetro vazio


def test_payload_da_lavagem_concluida_tem_a_hora_e_o_botao() -> None:
    params = templates.parametros("concluiu", ATENDIMENTO, hora="09:30")

    corpo = templates.payload(TELEFONE_DA_ANA, "lavagem_concluida", "pt_BR", params)

    componentes = corpo["template"]["components"]
    assert [p["text"] for p in componentes[0]["parameters"]] == [
        "Ana",
        "Onix (ABC1D23)",
        "Lavagem completa",
        "09:30",
    ]
    assert componentes[1] == {
        "type": "button",
        "sub_type": "url",
        "index": "0",
        "parameters": [{"type": "text", "text": "tokenDeTeste_1234567890"}],
    }


def test_payload_do_veiculo_entregue_nao_tem_botao() -> None:
    params = templates.parametros(
        "entrega", ATENDIMENTO, data_entrada="10/03/2027 - 09:00", data_saida="10/03/2027 - 09:45"
    )

    corpo = templates.payload(TELEFONE_DA_ANA, "veiculo_entregue", "pt_BR", params)

    assert [c["type"] for c in corpo["template"]["components"]] == ["body"]
    assert len(corpo["template"]["components"][0]["parameters"]) == 5


@pytest.mark.parametrize(
    ("celular", "esperado"),
    [
        ("+5581997934388", "5581997934388"),
        ("+55 (81) 99793-4388", "5581997934388"),
        ("5511987654321", "5511987654321"),
        ("+558133334444", None),  # fixo: sem o 9
        ("+15551234567", None),  # outro país
        ("+5581", None),
        ("", None),
        (None, None),
    ],
)
def test_telefone_no_formato_da_cloud_api(celular: str | None, esperado: str | None) -> None:
    assert para_whatsapp(celular) == esperado


# --- Outbox e modo console -----------------------------------------------------------------


def test_modo_console_registra_e_nao_chama_a_meta(ana: TestClient, consultar: Consultar) -> None:
    atendimento_id = ana_na_fila(ana)

    iniciar(ana)

    [aviso] = notificacoes(consultar)
    assert aviso["atendimento_id"] == atendimento_id
    assert (aviso["tipo"], aviso["template"], aviso["status"]) == (
        "iniciou",
        "lavagem_iniciada",
        "registrada",
    )
    assert aviso["telefone"] == TELEFONE_DA_ANA
    assert aviso["tentativas"] == 1
    params = json.loads(aviso["parametros"])
    assert params["corpo"][:3] == ["Ana", "Onix (ABC1D23)", "Lavagem simples"]
    token = consultar("SELECT token_acompanhamento FROM atendimentos WHERE id = ?", atendimento_id)[
        0
    ][0]
    assert params["botao"] == token


def test_sem_chave_pix_o_aviso_manda_pagar_no_balcao(ana: TestClient, consultar: Consultar) -> None:
    ana_na_fila(ana)
    iniciar(ana)

    [aviso] = notificacoes(consultar)
    assert json.loads(aviso["parametros"])["corpo"][3] == "é só pagar na retirada, no balcão"


def test_com_chave_pix_o_aviso_leva_a_chave(ana: TestClient, consultar: Consultar) -> None:
    cadastrar_pix(ana)
    ana_na_fila(ana)
    iniciar(ana)

    [aviso] = notificacoes(consultar)
    assert json.loads(aviso["parametros"])["corpo"][3] == "chave PIX (81) 98888-7777"


def test_cliente_sem_consentimento_fica_ignorada(ana: TestClient, consultar: Consultar) -> None:
    meta = ligar_cloud_api(ana)
    ana_na_fila(ana, consentimento=False)

    iniciar(ana)

    [aviso] = notificacoes(consultar)
    assert (aviso["status"], aviso["erro_codigo"]) == ("ignorada", "sem_consentimento")
    assert aviso["erro"] == "O cliente não autorizou avisos pelo WhatsApp"
    assert meta.pedidos == []


def test_balcao_sem_celular_fica_ignorado(ana: TestClient, consultar: Consultar) -> None:
    meta = ligar_cloud_api(ana)
    sem_celular = como(ana, "operador").post(
        f"{API}/atendimentos",
        json={"nome": "Caio", "placa": "XYZ9A88", "modelo": "Gol", "servico_id": 1},
    )
    assert sem_celular.status_code == 201
    iniciar(ana)

    [aviso] = notificacoes(consultar)
    assert aviso["status"] == "ignorada"
    assert aviso["telefone"] is None
    assert meta.pedidos == []


def test_celular_que_nao_e_brasileiro_fica_ignorado(
    ana: TestClient, consultar: Consultar, banco_temporario: Path
) -> None:
    meta = ligar_cloud_api(ana)
    atendimento_id = ana_na_fila(ana)
    con = sqlite3.connect(banco_temporario)
    with con:  # um celular antigo, gravado antes da validação de hoje
        con.execute(
            "UPDATE atendimentos SET celular = '+15551234567' WHERE id = ?", (atendimento_id,)
        )
    con.close()

    iniciar(ana)

    [aviso] = notificacoes(consultar)
    assert (aviso["status"], aviso["erro_codigo"]) == ("ignorada", "celular_invalido")
    assert meta.pedidos == []


def test_a_notificacao_nasce_na_mesma_transacao_da_mudanca_de_status(
    ana: TestClient, consultar: Consultar, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.modulos.atendimentos import rotas
    from app.modulos.notificacoes import outbox

    atendimento_id = ana_na_fila(ana)
    iniciar(ana)
    original = outbox.registrar

    def registrar_e_quebrar(*args: Any, **kwargs: Any) -> int | None:
        original(*args, **kwargs)  # a linha entra...
        raise RuntimeError("falha depois de gravar")  # ...e a transação é desfeita

    monkeypatch.setattr(rotas.outbox, "registrar", registrar_e_quebrar)

    with pytest.raises(RuntimeError):
        mudar_status(ana, atendimento_id, "concluido")

    assert [a["tipo"] for a in notificacoes(consultar)] == ["iniciou"]
    status = consultar("SELECT status FROM atendimentos WHERE id = ?", atendimento_id)[0][0]
    assert status == "em_lavagem"


def test_falha_na_mudanca_de_status_nao_cria_notificacao(
    ana: TestClient, consultar: Consultar
) -> None:
    atendimento_id = ana_na_fila(ana)
    iniciar(ana)

    # Entregar sem concluir antes: a transição é recusada, nada é gravado.
    resposta = mudar_status(ana, atendimento_id, "entregue", forma_pagamento="pix")

    assert resposta.status_code == 409
    assert [a["tipo"] for a in notificacoes(consultar)] == ["iniciou"]


# --- Cloud API: envio, novas tentativas e falhas definitivas -------------------------------


def test_cloud_api_envia_o_template_com_o_token_no_cabecalho(
    ana: TestClient, consultar: Consultar
) -> None:
    meta = ligar_cloud_api(ana)
    ana_na_fila(ana)

    iniciar(ana)

    [pedido] = meta.pedidos
    assert meta.urls == ["https://graph.facebook.com/v25.0/123456/messages"]
    assert meta.cabecalhos[0]["authorization"] == "Bearer token-secreto"
    assert pedido["to"] == TELEFONE_DA_ANA
    assert pedido["template"]["name"] == "lavagem_iniciada"
    [aviso] = notificacoes(consultar)
    assert (aviso["status"], aviso["wamid"], aviso["tentativas"]) == ("enviada", "wamid.1", 1)


@pytest.mark.parametrize(
    "falha",
    [
        resposta_erro(500, 1, "Erro interno"),
        resposta_erro(429, 130429, "Rate limit"),
        httpx.ReadTimeout("demorou"),
    ],
    ids=["500", "429", "timeout"],
)
def test_erro_temporario_tenta_de_novo_e_envia(
    ana: TestClient, consultar: Consultar, falha: httpx.Response | Exception
) -> None:
    meta = ligar_cloud_api(ana)
    meta.respostas = [falha, falha, resposta_ok()]
    ana_na_fila(ana)

    iniciar(ana)

    assert len(meta.pedidos) == 3
    [aviso] = notificacoes(consultar)
    assert (aviso["status"], aviso["tentativas"]) == ("enviada", 3)


def test_erro_temporario_desiste_depois_de_tres_novas_tentativas(
    ana: TestClient, consultar: Consultar
) -> None:
    meta = ligar_cloud_api(ana)
    meta.respostas = [resposta_erro(503, 2, "Fora do ar")] * 5
    ana_na_fila(ana)

    iniciar(ana)

    assert len(meta.pedidos) == 4  # a primeira + 3 novas tentativas
    [aviso] = notificacoes(consultar)
    assert (aviso["status"], aviso["tentativas"], aviso["erro"]) == ("falhou", 4, "Fora do ar")


def test_erro_400_falha_na_hora_com_o_codigo_da_meta(ana: TestClient, consultar: Consultar) -> None:
    meta = ligar_cloud_api(ana)
    meta.respostas = [resposta_erro(400, 132001, "Template name does not exist")]
    ana_na_fila(ana)

    iniciar(ana)

    assert len(meta.pedidos) == 1
    [aviso] = notificacoes(consultar)
    assert (aviso["status"], aviso["erro_codigo"], aviso["erro"]) == (
        "falhou",
        "132001",
        "Template name does not exist",
    )


def test_conta_bloqueada_131031_falha_sem_nova_tentativa_e_avisa_no_log_uma_vez(
    ana: TestClient,
    consultar: Consultar,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ProvedorCloudApi, "_avisou_conta_bloqueada", False)
    meta = ligar_cloud_api(ana)
    bloqueada = resposta_erro(400, 131031, "Business account has been locked")
    meta.respostas = [bloqueada, bloqueada]
    atendimento_id = ana_na_fila(ana)

    with caplog.at_level(logging.WARNING):
        iniciar(ana)
        assert mudar_status(ana, atendimento_id, "concluido").status_code == 200

    assert len(meta.pedidos) == 2  # um por aviso, nenhuma nova tentativa
    for aviso in notificacoes(consultar):
        assert (aviso["status"], aviso["erro_codigo"], aviso["erro"]) == (
            "falhou",
            "131031",
            MENSAGEM_CONTA_BLOQUEADA,
        )
    avisos_no_log = [r for r in caplog.records if "131031" in r.getMessage()]
    assert len(avisos_no_log) == 1


def test_o_token_de_acesso_nunca_vai_para_o_log(
    ana: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    ligar_cloud_api(ana)
    ana_na_fila(ana)

    with caplog.at_level(logging.DEBUG):
        iniciar(ana)

    assert "token-secreto" not in caplog.text


def test_numero_sem_o_9_da_meta_vira_o_destino_dos_proximos_envios(
    ana: TestClient, consultar: Consultar
) -> None:
    meta = ligar_cloud_api(ana)
    # A Meta identifica 5581997934388 como 558197934388 (sem o 9 depois do DDD).
    meta.respostas = [resposta_ok("wamid.1", WA_ID_SEM_O_9), resposta_ok("wamid.2", WA_ID_SEM_O_9)]
    atendimento_id = ana_na_fila(ana)

    iniciar(ana)
    assert mudar_status(ana, atendimento_id, "concluido").status_code == 200

    assert [p["to"] for p in meta.pedidos] == [TELEFONE_DA_ANA, WA_ID_SEM_O_9]
    [contato] = consultar("SELECT telefone, wa_id FROM whatsapp_contatos")
    assert tuple(contato) == (TELEFONE_DA_ANA, WA_ID_SEM_O_9)


# --- Desfazer ------------------------------------------------------------------------------


def test_desfazer_o_inicio_ignora_o_aviso_que_ainda_nao_saiu(
    ana: TestClient, consultar: Consultar, monkeypatch: pytest.MonkeyPatch
) -> None:
    despachante = ana.app.state.whatsapp  # type: ignore[attr-defined]

    async def nao_enviar(ids: list[int]) -> None:  # o envio ainda não aconteceu
        return None

    monkeypatch.setattr(despachante, "processar", nao_enviar)
    atendimento_id = ana_na_fila(ana)
    iniciar(ana)

    assert mudar_status(ana, atendimento_id, "aguardando").status_code == 200

    [aviso] = notificacoes(consultar)
    assert (aviso["status"], aviso["erro_codigo"]) == ("ignorada", "acao_desfeita")


# --- Configuração na subida ----------------------------------------------------------------


def test_whatsapp_ativo_sem_credenciais_impede_a_subida(monkeypatch: pytest.MonkeyPatch) -> None:
    for nome in (
        "WHATSAPP_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_SEGREDO_APP",
        "WHATSAPP_TOKEN_VERIFICACAO",
    ):
        monkeypatch.setenv(nome, "")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")

    with pytest.raises(ValidationError) as erro:
        Settings(WHATSAPP_ATIVO=True, _env_file=None)  # type: ignore[call-arg]

    texto = str(erro.value)
    assert "WHATSAPP_TOKEN" in texto
    assert "WHATSAPP_SEGREDO_APP" in texto
    assert "WHATSAPP_TOKEN_VERIFICACAO" in texto
    assert "WHATSAPP_PHONE_NUMBER_ID," not in texto  # esse foi preenchido


def test_whatsapp_desligado_nao_exige_credenciais() -> None:
    config = Settings(WHATSAPP_ATIVO=False, _env_file=None)  # type: ignore[call-arg]

    assert config.whatsapp_modo == "console"
    assert config.url_acompanhamento("abc") == "http://localhost:5173/acompanhar/abc"
