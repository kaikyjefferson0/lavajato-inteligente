"""Apoio dos testes do WhatsApp: o fluxo da Ana até a vaga e uma Meta falsa (MockTransport).

Nenhum teste fala com a Meta de verdade: o `ProvedorCloudApi` recebe um `httpx2.MockTransport`
que devolve as respostas da fila `respostas` e guarda cada pedido em `pedidos`.
"""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2 as httpx
from fastapi.testclient import TestClient

from app.modulos.notificacoes.provedores import ProvedorCloudApi
from tests.conftest import entrar

API = "/api/v1"
CELULAR_DA_ANA = "+5581997934388"
TELEFONE_DA_ANA = "5581997934388"
WA_ID_SEM_O_9 = "558197934388"


def como(http: TestClient, quem: str) -> TestClient:
    entrar(http, f"{quem}@exemplo.com")
    return http


def criar_pessoas(novo_usuario: Callable[..., int]) -> None:
    novo_usuario("cliente", email="ana@exemplo.com", nome="Ana Souza")
    novo_usuario("operador", email="operador@exemplo.com")
    novo_usuario("admin", email="admin@exemplo.com")


def mudar_celular(banco: Path, email: str, celular: str | None) -> None:
    con = sqlite3.connect(banco)
    try:
        with con:
            con.execute("UPDATE usuarios SET celular = ? WHERE email = ?", (celular, email))
    finally:
        con.close()


def ana_na_fila(http: TestClient, *, consentimento: bool = True) -> int:
    """Ana agenda 09:30 (com ou sem o aviso pelo WhatsApp) e o operador faz o check-in."""
    resposta = como(http, "ana").post(
        f"{API}/atendimentos",
        json={
            "servico_id": 1,
            "data": "2027-03-10",
            "horario": "09:30",
            "placa": "ABC1D23",
            "modelo": "Onix",
            "avisar_whatsapp": consentimento,
        },
    )
    assert resposta.status_code == 201, resposta.text
    atendimento_id = resposta.json()["id"]
    chegou = como(http, "operador").patch(
        f"{API}/atendimentos/{atendimento_id}/status", json={"status": "aguardando"}
    )
    assert chegou.status_code == 200, chegou.text
    return atendimento_id


def iniciar(http: TestClient) -> Any:
    resposta = como(http, "operador").post(f"{API}/fila/proximo", json={})
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def mudar_status(http: TestClient, atendimento_id: int, status: str, **extra: Any) -> Any:
    return como(http, "operador").patch(
        f"{API}/atendimentos/{atendimento_id}/status", json={"status": status, **extra}
    )


def resposta_ok(wamid: str = "wamid.1", wa_id: str = TELEFONE_DA_ANA) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "messaging_product": "whatsapp",
            "contacts": [{"input": TELEFONE_DA_ANA, "wa_id": wa_id}],
            "messages": [{"id": wamid}],
        },
    )


def resposta_erro(status: int, codigo: int, mensagem: str = "Erro") -> httpx.Response:
    return httpx.Response(
        status, json={"error": {"message": mensagem, "type": "OAuthException", "code": codigo}}
    )


@dataclass
class MetaFalsa:
    respostas: list[httpx.Response | Exception] = field(default_factory=list)
    pedidos: list[dict[str, Any]] = field(default_factory=list)
    cabecalhos: list[dict[str, str]] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)

    def responder(self, pedido: httpx.Request) -> httpx.Response:
        self.pedidos.append(json.loads(pedido.content))
        self.cabecalhos.append(dict(pedido.headers))
        self.urls.append(str(pedido.url))
        resposta = self.respostas.pop(0) if self.respostas else resposta_ok()
        if isinstance(resposta, Exception):
            raise resposta
        return resposta


def ligar_cloud_api(http: TestClient) -> MetaFalsa:
    """Troca o provedor console pela Cloud API falando com a Meta falsa, sem esperas."""
    meta = MetaFalsa()
    despachante = http.app.state.whatsapp  # type: ignore[attr-defined]
    despachante.provedor = ProvedorCloudApi(
        token="token-secreto",
        phone_number_id="123456",
        versao="v25.0",
        transporte=httpx.MockTransport(meta.responder),
    )
    despachante.esperas = (0.0, 0.0, 0.0)
    return meta
