"""Avisos por WhatsApp na tela da equipe: interruptores do admin, modo e o status no card.

Relógio fixo (`relogio`): quarta, 10/03/2027, 09:00 em Recife. Serviço 1 = Lavagem simples.
"""

import hashlib
import hmac
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import RAIZ_REPOSITORIO, settings
from app.modulos.mensagens.textos import carregar_textos
from tests.apoio_whatsapp import (
    API,
    CELULAR_DA_ANA,
    ana_na_fila,
    como,
    criar_pessoas,
    iniciar,
    ligar_cloud_api,
    mudar_celular,
    mudar_status,
    resposta_ok,
)
from tests.conftest import Relogio

Consultar = Callable[..., list[sqlite3.Row]]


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


def usar_textos_reais(http: TestClient) -> None:
    """Os textos de config/mensagens-bot.json, que levam o {link} de acompanhamento."""
    arquivo = RAIZ_REPOSITORIO / "config" / "mensagens-bot.json"
    http.app.state.mensagens_bot = carregar_textos(arquivo)  # type: ignore[attr-defined]


# --- Interruptores do admin ----------------------------------------------------------------


def test_entrega_vem_desligada_por_padrao(ana: TestClient, consultar: Consultar) -> None:
    atendimento_id = ana_na_fila(ana)
    iniciar(ana)
    assert mudar_status(ana, atendimento_id, "concluido").status_code == 200
    assert mudar_status(ana, atendimento_id, "entregue", forma_pagamento="pix").status_code == 200

    assert [a["tipo"] for a in notificacoes(consultar)] == ["iniciou", "concluiu"]
    corpo = como(ana, "admin").get(f"{API}/configuracoes").json()
    assert corpo["whatsapp_avisos"] == ["iniciou", "concluiu"]
    assert corpo["whatsapp_modo"] == "console"


def test_admin_liga_a_entrega_e_desliga_o_inicio(ana: TestClient, consultar: Consultar) -> None:
    resposta = como(ana, "admin").patch(
        f"{API}/configuracoes", json={"whatsapp_avisos": ["entrega", "concluiu"]}
    )
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["whatsapp_avisos"] == ["concluiu", "entrega"]

    atendimento_id = ana_na_fila(ana)
    iniciar(ana)
    assert mudar_status(ana, atendimento_id, "concluido").status_code == 200
    assert mudar_status(ana, atendimento_id, "entregue", forma_pagamento="pix").status_code == 200

    avisos = notificacoes(consultar)
    assert [(a["tipo"], a["template"]) for a in avisos] == [
        ("concluiu", "lavagem_concluida"),
        ("entrega", "veiculo_entregue"),
    ]
    historico = consultar(
        "SELECT valor_novo FROM configuracoes_historico WHERE chave = 'whatsapp_avisos'"
    )
    assert [h[0] for h in historico] == ["concluiu,entrega"]


def test_desligar_todos_os_avisos(ana: TestClient, consultar: Consultar) -> None:
    resposta = como(ana, "admin").patch(f"{API}/configuracoes", json={"whatsapp_avisos": []})
    assert resposta.json()["whatsapp_avisos"] == []

    ana_na_fila(ana)
    iniciar(ana)

    assert notificacoes(consultar) == []


@pytest.mark.parametrize("quem", ["operador", "ana"])
def test_so_o_admin_muda_os_avisos(ana: TestClient, quem: str) -> None:
    resposta = como(ana, quem).patch(f"{API}/configuracoes", json={"whatsapp_avisos": []})

    assert resposta.status_code == 403


def test_aviso_desconhecido_e_recusado(ana: TestClient) -> None:
    resposta = como(ana, "admin").patch(
        f"{API}/configuracoes", json={"whatsapp_avisos": ["agendado"]}
    )

    assert resposta.status_code == 422


def test_operador_ve_o_status_do_aviso_e_o_texto_para_o_wa_me(
    ana: TestClient, consultar: Consultar
) -> None:
    usar_textos_reais(ana)
    atendimento_id = ana_na_fila(ana)
    iniciar(ana)

    fila = como(ana, "operador").get(f"{API}/fila").json()

    assert fila["whatsapp_modo"] == "console"
    [lavando] = fila["em_lavagem"]
    aviso = lavando["whatsapp"]
    assert (aviso["tipo"], aviso["status"]) == ("iniciou", "registrada")
    token = consultar("SELECT token_acompanhamento FROM atendimentos WHERE id = ?", atendimento_id)[
        0
    ][0]
    assert aviso["texto"].startswith("Olá, Ana Souza! Começamos a lavagem do seu Onix (ABC1D23).")
    assert aviso["texto"].endswith(f"Acompanhe: http://localhost:5173/acompanhar/{token}")
    assert "chave PIX" not in aviso["texto"]  # sem chave cadastrada, a frase do PIX some


def test_texto_da_conclusao_tem_a_hora_e_o_link(ana: TestClient, consultar: Consultar) -> None:
    usar_textos_reais(ana)
    atendimento_id = ana_na_fila(ana)
    iniciar(ana)
    assert mudar_status(ana, atendimento_id, "concluido").status_code == 200

    [pronto] = como(ana, "operador").get(f"{API}/fila").json()["concluidos"]

    assert pronto["whatsapp"]["tipo"] == "concluiu"
    assert "Lavagem simples concluída às 09:00. Pode vir buscar!" in pronto["whatsapp"]["texto"]
    assert "/acompanhar/" in pronto["whatsapp"]["texto"]


def test_status_do_webhook_chega_ao_card_do_operador(
    ana: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "WHATSAPP_SEGREDO_APP", SecretStr("segredo"))
    meta = ligar_cloud_api(ana)
    meta.respostas = [resposta_ok("wamid.1")]
    ana_na_fila(ana)
    iniciar(ana)
    corpo = json.dumps(
        {"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.1", "status": "read"}]}}]}]}
    ).encode()
    assinatura = "sha256=" + hmac.new(b"segredo", corpo, hashlib.sha256).hexdigest()

    resposta = ana.post(
        f"{API}/webhooks/whatsapp",
        content=corpo,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": assinatura},
    )

    assert resposta.status_code == 200
    [lavando] = como(ana, "operador").get(f"{API}/fila").json()["em_lavagem"]
    assert lavando["whatsapp"]["status"] == "lida"


def test_modo_console_aparece_para_o_operador_e_o_admin(ana: TestClient) -> None:
    assert como(ana, "operador").get(f"{API}/fila").json()["whatsapp_modo"] == "console"
    assert como(ana, "admin").get(f"{API}/configuracoes").json()["whatsapp_modo"] == "console"
    assert "whatsapp_modo" not in como(ana, "operador").get(f"{API}/configuracoes").json()
