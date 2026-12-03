"""IP do cliente atrás de proxies (app/core/rede.py) e os limites por IP que dependem dele."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.core.config import settings
from app.core.rede import ip_do_cliente

LOGIN = "/api/v1/sessoes"


def _requisicao(*xff: str, socket: str = "10.0.0.9") -> Request:
    cabecalhos = [(b"x-forwarded-for", valor.encode()) for valor in xff]
    return Request({"type": "http", "headers": cabecalhos, "client": (socket, 1234)})


def test_sem_proxies_vale_o_ip_da_conexao_e_o_cabecalho_e_ignorado() -> None:
    assert ip_do_cliente(_requisicao("1.1.1.1"), proxies=0) == "10.0.0.9"


@pytest.mark.parametrize(
    ("xff", "proxies", "esperado"),
    [
        # Render: o Cloudflare acrescenta o cliente; o proxy do Render, o IP do Cloudflare.
        (("200.1.1.1, 104.22.0.1",), 2, "200.1.1.1"),
        # O cliente inventa entradas à esquerda: continuam ignoradas.
        (("6.6.6.6, 7.7.7.7, 200.1.1.1, 104.22.0.1",), 2, "200.1.1.1"),
        # Um proxy só: a última entrada.
        (("6.6.6.6, 200.1.1.1",), 1, "200.1.1.1"),
        # Vários cabeçalhos valem como um, na ordem; espaços e vazios não contam.
        (("6.6.6.6", " 200.1.1.1 ,, 104.22.0.1 "), 2, "200.1.1.1"),
        # IPv6.
        (("2001:db8::1, 104.22.0.1",), 2, "2001:db8::1"),
    ],
)
def test_com_proxies_o_cliente_vem_da_direita(
    xff: tuple[str, ...], proxies: int, esperado: str
) -> None:
    assert ip_do_cliente(_requisicao(*xff), proxies=proxies) == esperado


def test_cabecalho_curto_ou_ausente_cai_no_ip_da_conexao() -> None:
    assert ip_do_cliente(_requisicao("104.22.0.1"), proxies=2) == "10.0.0.9"
    assert ip_do_cliente(_requisicao(), proxies=2) == "10.0.0.9"


def test_usa_a_configuracao_quando_nao_recebe_o_numero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PROXIES_CONFIAVEIS", 2)
    assert ip_do_cliente(_requisicao("6.6.6.6, 200.1.1.1, 104.22.0.1")) == "200.1.1.1"


def _falhar(cliente: TestClient, xff: str) -> int:
    corpo = {"email": "cliente@exemplo.com", "senha": "senhaerrada1"}
    return cliente.post(LOGIN, json=corpo, headers={"X-Forwarded-For": xff}).status_code


def test_inventar_o_x_forwarded_for_nao_escapa_do_limite_de_login(
    cliente: TestClient, novo_usuario: Callable[..., int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "PROXIES_CONFIAVEIS", 2)
    novo_usuario()

    # A cada tentativa o atacante muda a entrada da esquerda; o Cloudflare sempre põe o IP real.
    codigos = [_falhar(cliente, f"9.9.9.{i}, 200.1.1.1, 104.22.0.1") for i in range(6)]

    assert codigos == [401] * 5 + [429]


def test_clientes_atras_do_mesmo_proxy_tem_limites_separados(
    cliente: TestClient, novo_usuario: Callable[..., int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "PROXIES_CONFIAVEIS", 2)
    novo_usuario()
    for _ in range(5):
        _falhar(cliente, "200.1.1.1, 104.22.0.1")

    # Outro cliente, pela mesma borda do Cloudflare, não herda o bloqueio.
    assert _falhar(cliente, "200.2.2.2, 104.22.0.1") == 401
