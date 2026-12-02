"""Webhook de status do WhatsApp: verificação, assinatura, transições e idempotência."""

import hashlib
import hmac
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import settings
from app.modulos.notificacoes.provedores import MENSAGEM_CONTA_BLOQUEADA
from tests.apoio_whatsapp import (
    CELULAR_DA_ANA,
    TELEFONE_DA_ANA,
    WA_ID_SEM_O_9,
    ana_na_fila,
    criar_pessoas,
    iniciar,
    ligar_cloud_api,
    mudar_celular,
    resposta_ok,
)
from tests.conftest import Relogio

Consultar = Callable[..., list[sqlite3.Row]]
URL = "/api/v1/webhooks/whatsapp"
SEGREDO = "segredo-do-app"
TOKEN_VERIFICACAO = "token-de-verificacao"


@pytest.fixture(autouse=True)
def credenciais(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "WHATSAPP_SEGREDO_APP", SecretStr(SEGREDO))
    monkeypatch.setattr(settings, "WHATSAPP_TOKEN_VERIFICACAO", SecretStr(TOKEN_VERIFICACAO))


@pytest.fixture
def enviada(
    cliente: TestClient,
    novo_usuario: Callable[..., int],
    relogio: Relogio,
    banco_temporario: Path,
) -> TestClient:
    """A Ana na vaga, com o aviso de início enviado pela Meta falsa (wamid.1)."""
    criar_pessoas(novo_usuario)
    mudar_celular(banco_temporario, "ana@exemplo.com", CELULAR_DA_ANA)
    meta = ligar_cloud_api(cliente)
    meta.respostas = [resposta_ok("wamid.1")]
    ana_na_fila(cliente)
    iniciar(cliente)
    return cliente


def assinar(corpo: bytes, segredo: str = SEGREDO) -> str:
    return "sha256=" + hmac.new(segredo.encode(), corpo, hashlib.sha256).hexdigest()


def evento(*statuses: dict[str, Any]) -> bytes:
    return json.dumps(
        {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "id": "WABA",
                    "changes": [
                        {
                            "field": "messages",
                            "value": {"messaging_product": "whatsapp", "statuses": list(statuses)},
                        }
                    ],
                }
            ],
        }
    ).encode()


def status(novo: str, wamid: str = "wamid.1", **extra: Any) -> dict[str, Any]:
    return {"id": wamid, "status": novo, "timestamp": "1800000000", **extra}


def postar(http: TestClient, corpo: bytes, assinatura: str | None = None) -> Any:
    cabecalhos = {"Content-Type": "application/json"}
    if assinatura is not None:
        cabecalhos["X-Hub-Signature-256"] = assinatura
    return http.post(URL, content=corpo, headers=cabecalhos)


def status_atual(consultar: Consultar) -> str:
    return consultar("SELECT status FROM notificacoes WHERE wamid = 'wamid.1'")[0][0]


# --- GET: verificação da Meta --------------------------------------------------------------


def test_verificacao_devolve_o_desafio(cliente: TestClient) -> None:
    resposta = cliente.get(
        URL,
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": TOKEN_VERIFICACAO,
            "hub.challenge": "1158201444",
        },
    )

    assert resposta.status_code == 200
    assert resposta.text == "1158201444"


@pytest.mark.parametrize(
    "params",
    [
        {"hub.mode": "subscribe", "hub.verify_token": "errado", "hub.challenge": "1"},
        {"hub.mode": "unsubscribe", "hub.verify_token": TOKEN_VERIFICACAO, "hub.challenge": "1"},
        {"hub.mode": "subscribe", "hub.challenge": "1"},
    ],
)
def test_verificacao_com_token_errado_da_403(cliente: TestClient, params: dict[str, str]) -> None:
    assert cliente.get(URL, params=params).status_code == 403


def test_verificacao_sem_token_configurado_da_403(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "WHATSAPP_TOKEN_VERIFICACAO", None)
    params = {"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "1"}

    assert cliente.get(URL, params=params).status_code == 403


# --- POST: assinatura ----------------------------------------------------------------------


def test_assinatura_valida_atualiza_o_status(enviada: TestClient, consultar: Consultar) -> None:
    corpo = evento(status("delivered", recipient_id=TELEFONE_DA_ANA))

    resposta = postar(enviada, corpo, assinar(corpo))

    assert resposta.status_code == 200
    assert status_atual(consultar) == "entregue"


@pytest.mark.parametrize(
    "assinatura",
    [None, "sha256=00", "md5=abc", "SEM_PREFIXO", assinar(b"outro corpo"), "segredo"],
    ids=["ausente", "curta", "algoritmo", "sem-prefixo", "outro-corpo", "texto"],
)
def test_assinatura_invalida_da_401_e_nao_muda_nada(
    enviada: TestClient, consultar: Consultar, assinatura: str | None
) -> None:
    corpo = evento(status("read"))

    resposta = postar(enviada, corpo, assinatura)

    assert resposta.status_code == 401
    assert status_atual(consultar) == "enviada"


def test_assinatura_feita_com_outro_segredo_da_401(enviada: TestClient) -> None:
    corpo = evento(status("read"))

    assert postar(enviada, corpo, assinar(corpo, "outro-segredo")).status_code == 401


def test_sem_segredo_configurado_recusa_tudo(
    enviada: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "WHATSAPP_SEGREDO_APP", None)
    corpo = evento(status("read"))

    assert postar(enviada, corpo, assinar(corpo)).status_code == 401


# --- Transições e idempotência -------------------------------------------------------------


def test_transicoes_enviada_entregue_lida(enviada: TestClient, consultar: Consultar) -> None:
    for meta, esperado in [("sent", "enviada"), ("delivered", "entregue"), ("read", "lida")]:
        corpo = evento(status(meta))
        assert postar(enviada, corpo, assinar(corpo)).status_code == 200
        assert status_atual(consultar) == esperado


def test_mesmo_evento_duas_vezes_e_status_atrasado_nao_voltam(
    enviada: TestClient, consultar: Consultar
) -> None:
    lida = evento(status("read"))
    atrasada = evento(status("delivered"))

    for corpo in (lida, lida, atrasada, evento(status("sent"))):
        assert postar(enviada, corpo, assinar(corpo)).status_code == 200

    assert status_atual(consultar) == "lida"


def test_falha_entregue_pela_meta_guarda_o_motivo(
    enviada: TestClient, consultar: Consultar
) -> None:
    corpo = evento(
        status(
            "failed",
            errors=[
                {
                    "code": 131026,
                    "title": "Message undeliverable",
                    "error_data": {"details": "Número sem WhatsApp"},
                }
            ],
        )
    )

    assert postar(enviada, corpo, assinar(corpo)).status_code == 200

    [linha] = consultar("SELECT status, erro_codigo, erro FROM notificacoes")
    assert tuple(linha) == ("falhou", "131026", "Número sem WhatsApp")


def test_falha_131031_no_webhook_usa_a_mensagem_amigavel(
    enviada: TestClient, consultar: Consultar
) -> None:
    corpo = evento(status("failed", errors=[{"code": 131031, "title": "Account locked"}]))

    assert postar(enviada, corpo, assinar(corpo)).status_code == 200

    [linha] = consultar("SELECT status, erro_codigo, erro FROM notificacoes")
    assert tuple(linha) == ("falhou", "131031", MENSAGEM_CONTA_BLOQUEADA)


def test_falha_depois_de_lida_e_ignorada(enviada: TestClient, consultar: Consultar) -> None:
    for corpo in (evento(status("read")), evento(status("failed", errors=[{"code": 1}]))):
        postar(enviada, corpo, assinar(corpo))

    assert status_atual(consultar) == "lida"


def test_wamid_desconhecido_e_corpo_sem_status_respondem_200(enviada: TestClient) -> None:
    desconhecido = evento(status("read", wamid="wamid.de.outro.sistema"))
    mensagem_recebida = json.dumps({"entry": [{"changes": [{"value": {"messages": []}}]}]}).encode()

    for corpo in (desconhecido, mensagem_recebida, b"nao e json"):
        assert postar(enviada, corpo, assinar(corpo)).status_code == 200


def test_webhook_casa_pelo_wamid_e_guarda_o_wa_id_sem_o_9(
    enviada: TestClient, consultar: Consultar
) -> None:
    corpo = evento(status("delivered", recipient_id=WA_ID_SEM_O_9))

    assert postar(enviada, corpo, assinar(corpo)).status_code == 200

    assert status_atual(consultar) == "entregue"
    [contato] = consultar("SELECT telefone, wa_id FROM whatsapp_contatos")
    assert tuple(contato) == (TELEFONE_DA_ANA, WA_ID_SEM_O_9)
