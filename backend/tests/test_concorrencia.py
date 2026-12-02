"""Corridas reais no PostgreSQL: duas requisições juntas pela última vaga e pela mesma placa.

No READ COMMITTED, duas transações leem "ocupados < vagas" e as duas gravam. O que impede isso
é o advisory lock de `transacao_imediata`. Para a corrida não depender da sorte, os testes abrem
uma janela entre a leitura e a gravação (um `sleep` depois da conferência): sem a trava, as duas
passariam (os testes de controle mostram isso).
"""

import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.banco import Conexao, transacao
from app.modulos.agenda import servico as agenda
from app.modulos.atendimentos import repositorio
from app.modulos.atendimentos import rotas as rotas_atendimentos
from tests.conftest import Relogio, entrar

API = "/api/v1/atendimentos"
AMANHA = "2027-03-11"
JANELA_S = 0.4  # tempo entre a conferência e a gravação


@pytest.fixture
def pessoas(cliente: TestClient, novo_usuario: Callable[..., int], relogio: Relogio) -> None:
    novo_usuario("cliente", email="ana@exemplo.com", nome="Ana Souza")
    novo_usuario("cliente", email="bia@exemplo.com", nome="Bia Lima")
    novo_usuario("operador", email="operador@exemplo.com")
    novo_usuario("admin", email="admin@exemplo.com")


def _logado(cliente: TestClient, quem: str) -> TestClient:
    http = TestClient(cliente.app)  # cada um com o próprio cookie
    entrar(http, f"{quem}@exemplo.com")
    return http


def _ao_mesmo_tempo(pedidos: list[Callable[[], Any]]) -> list[tuple[int, str | None]]:
    """Dispara os pedidos juntos. Devolve (status, código de erro), em ordem de status."""
    largada = threading.Barrier(len(pedidos))

    def rodar(pedido: Callable[[], Any]) -> tuple[int, str | None]:
        largada.wait()
        resposta = pedido()
        codigo = resposta.json().get("erro", {}).get("codigo") if resposta.is_error else None
        return resposta.status_code, codigo

    with ThreadPoolExecutor(max_workers=len(pedidos)) as grupo:
        return sorted(grupo.map(rodar, pedidos), key=lambda r: r[0])


def _agendar(http: TestClient, placa: str) -> Callable[[], Any]:
    corpo = {"servico_id": 1, "data": AMANHA, "horario": "10:00", "placa": placa, "modelo": "Gol"}
    return lambda: http.post(API, json=corpo)


def _no_balcao(http: TestClient, nome: str, placa: str) -> Callable[[], Any]:
    corpo = {"nome": nome, "placa": placa, "modelo": "Uno", "servico_id": 2}
    return lambda: http.post(API, json=corpo)


def _com_janela(monkeypatch: pytest.MonkeyPatch, modulo: Any, nome: str) -> None:
    """Depois da conferência original, espera: a outra requisição tem tempo de conferir também."""
    original = getattr(modulo, nome)

    def devagar(*args: Any, **kwargs: Any) -> Any:
        resultado = original(*args, **kwargs)
        time.sleep(JANELA_S)
        return resultado

    monkeypatch.setattr(modulo, nome, devagar)


@contextmanager
def _transacao_sem_trava(conexao: Conexao) -> Iterator[None]:
    with transacao(conexao):
        yield


def _sem_trava(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rotas_atendimentos, "transacao_imediata", _transacao_sem_trava)


def _lista_do_dia(cliente: TestClient, dia: str) -> list[dict[str, Any]]:
    return _logado(cliente, "operador").get(API, params={"data": dia}).json()["itens"]


# --- última vaga do horário ------------------------------------------------------------------


def test_ultima_vaga_disputada_so_uma_entra_e_a_outra_recebe_409(
    cliente: TestClient,
    pessoas: None,
    configurar: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configurar(vagas="1")
    _com_janela(monkeypatch, agenda.atendimentos, "ocupados_no_horario")
    ana, bia = _logado(cliente, "ana"), _logado(cliente, "bia")

    resultados = _ao_mesmo_tempo([_agendar(ana, "AAA1111"), _agendar(bia, "BBB2222")])

    assert resultados == [(201, None), (409, "horario_lotado")]
    assert len(_lista_do_dia(cliente, AMANHA)) == 1


def test_controle_sem_a_trava_as_duas_ocupariam_a_mesma_vaga(
    cliente: TestClient,
    pessoas: None,
    configurar: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prova que o teste acima pega o problema: sem o advisory lock, o horário estoura."""
    configurar(vagas="1")
    _com_janela(monkeypatch, agenda.atendimentos, "ocupados_no_horario")
    _sem_trava(monkeypatch)
    ana, bia = _logado(cliente, "ana"), _logado(cliente, "bia")

    resultados = _ao_mesmo_tempo([_agendar(ana, "AAA1111"), _agendar(bia, "BBB2222")])

    assert resultados == [(201, None), (201, None)]
    assert len(_lista_do_dia(cliente, AMANHA)) == 2


# --- mesma placa (P2) -------------------------------------------------------------------------


def test_mesma_placa_ao_mesmo_tempo_da_409_placa_ativa(
    cliente: TestClient, pessoas: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _com_janela(monkeypatch, repositorio, "recusar_se_ocupado")
    operador, admin = _logado(cliente, "operador"), _logado(cliente, "admin")

    resultados = _ao_mesmo_tempo(
        [_no_balcao(operador, "Carlos", "XYZ9876"), _no_balcao(admin, "Carla", "XYZ9876")]
    )

    assert resultados == [(201, None), (409, "placa_ativa")]


def test_mesma_placa_pelo_indice_unico_continua_409_e_nao_500(
    cliente: TestClient, pessoas: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem a conferência e sem a trava, quem decide é o índice único parcial: o erro do Postgres
    (pelo nome do índice em `diag.constraint_name`) vira o mesmo 409 `placa_ativa`."""
    monkeypatch.setattr(repositorio, "recusar_se_ocupado", lambda *_a, **_k: time.sleep(JANELA_S))
    _sem_trava(monkeypatch)
    operador, admin = _logado(cliente, "operador"), _logado(cliente, "admin")

    resultados = _ao_mesmo_tempo(
        [_no_balcao(operador, "Carlos", "XYZ9876"), _no_balcao(admin, "Carla", "XYZ9876")]
    )

    assert resultados == [(201, None), (409, "placa_ativa")]


def test_mesma_conta_pelo_indice_unico_da_409_pedido_ativo(
    cliente: TestClient, pessoas: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(repositorio, "recusar_se_ocupado", lambda *_a, **_k: time.sleep(JANELA_S))
    _sem_trava(monkeypatch)
    ana1, ana2 = _logado(cliente, "ana"), _logado(cliente, "ana")

    resultados = _ao_mesmo_tempo([_agendar(ana1, "AAA1111"), _agendar(ana2, "BBB2222")])

    assert resultados == [(201, None), (409, "pedido_ativo")]
