"""Tempo real (seção 11): o hub em memória e o SSE de GET /eventos.

Os testes de /eventos usam httpx AsyncClient com um ASGITransport que entrega o corpo aos pedaços
(`tests/sse.py`) e o lifespan do app rodando no mesmo loop do teste. Relógio fixo: quarta,
10/03/2027, 09:00 em Recife (12:00 UTC).
"""

import asyncio
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import httpx2 as httpx
import pytest

from app.core.relogio import agora
from app.main import criar_app
from app.modulos.tempo_real.hub import FIM, Hub
from tests.conftest import SENHA_PADRAO, conectar_banco
from tests.sse import LeitorSSE, TransporteComStreaming

API = "/api/v1"
MOMENTO = datetime(2027, 3, 10, 12, 0, tzinfo=UTC)  # 09:00 em Recife


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# --- Hub ---------------------------------------------------------------------------------


def _hub_com_visoes() -> tuple[Hub, list[datetime]]:
    calculos: list[datetime] = []

    def calcular(momento: datetime) -> Callable[[int, str], dict[str, Any]]:
        calculos.append(momento)
        return lambda usuario_id, papel: {"para": usuario_id, "papel": papel}

    return Hub(calcular), calculos


@pytest.mark.anyio
async def test_hub_entrega_a_mensagem_so_as_conexoes_do_dono() -> None:
    hub, _ = _hub_com_visoes()
    hub.iniciar(asyncio.get_running_loop())
    aba1 = hub.inscrever(1, "cliente", sessao_id=10)
    aba2 = hub.inscrever(1, "cliente", sessao_id=11)
    outra = hub.inscrever(2, "cliente", sessao_id=20)
    operador = hub.inscrever(3, "operador", sessao_id=30)

    hub.publicar_mensagem(1, {"id": 7})
    hub.publicar_mensagem(None, {"id": 8})  # balcão: ninguém recebe

    assert aba1.fila.get_nowait() == ("mensagem", {"id": 7})
    assert aba2.fila.get_nowait() == ("mensagem", {"id": 7})
    assert outra.fila.empty() and operador.fila.empty()
    assert aba1.fila.empty()
    await hub.parar()


@pytest.mark.anyio
async def test_hub_calcula_uma_vez_e_cada_conexao_recebe_a_sua_visao() -> None:
    hub, calculos = _hub_com_visoes()
    hub.iniciar(asyncio.get_running_loop())
    cliente = hub.inscrever(1, "cliente", sessao_id=10)
    operador = hub.inscrever(3, "operador", sessao_id=30)

    hub.publicar_fila(MOMENTO)
    hub.publicar_fila(MOMENTO)  # chega junto: o hub junta os dois avisos

    assert await asyncio.wait_for(cliente.fila.get(), 2) == (
        "fila",
        {"para": 1, "papel": "cliente"},
    )
    assert await asyncio.wait_for(operador.fila.get(), 2) == (
        "fila",
        {"para": 3, "papel": "operador"},
    )
    assert calculos == [MOMENTO]
    await hub.parar()


@pytest.mark.anyio
async def test_hub_aceita_publicar_de_outra_thread() -> None:
    hub, _ = _hub_com_visoes()
    hub.iniciar(asyncio.get_running_loop())
    conexao = hub.inscrever(1, "cliente", sessao_id=10)

    thread = threading.Thread(target=hub.publicar_mensagem, args=(1, {"id": 1}))
    thread.start()
    thread.join()

    assert await asyncio.wait_for(conexao.fila.get(), 2) == ("mensagem", {"id": 1})
    await hub.parar()


@pytest.mark.anyio
async def test_hub_desinscrever_e_encerrar() -> None:
    hub, _ = _hub_com_visoes()
    hub.iniciar(asyncio.get_running_loop())
    saiu = hub.inscrever(1, "cliente", sessao_id=10)
    fica = hub.inscrever(1, "cliente", sessao_id=11)
    outro = hub.inscrever(2, "cliente", sessao_id=20)

    hub.desinscrever(saiu)
    hub.encerrar_usuario(1)
    hub.encerrar_sessao(20)

    assert hub.conexoes == 2
    assert saiu.fila.empty()
    assert fica.fila.get_nowait() is FIM
    assert outro.fila.get_nowait() is FIM
    await hub.parar()


def test_hub_sem_servidor_ignora_os_avisos() -> None:
    hub, calculos = _hub_com_visoes()

    hub.publicar_fila(MOMENTO)
    hub.publicar_mensagem(1, {"id": 1})

    assert calculos == []


# --- GET /eventos ------------------------------------------------------------------------


@pytest.fixture
def app() -> Any:
    aplicacao = criar_app()
    aplicacao.dependency_overrides[agora] = lambda: MOMENTO
    return aplicacao


@asynccontextmanager
async def no_ar(app: Any) -> AsyncIterator[None]:
    """Roda o lifespan (migrações, textos do bot e o hub) no loop do teste."""
    async with app.router.lifespan_context(app):
        yield


@asynccontextmanager
async def logado(app: Any, email: str) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=TransporteComStreaming(app), base_url="http://teste"
    ) as http:
        resposta = await http.post(f"{API}/sessoes", json={"email": email, "senha": SENHA_PADRAO})
        assert resposta.status_code == 201, resposta.text
        yield http


@asynccontextmanager
async def ouvindo(http: httpx.AsyncClient) -> AsyncIterator[LeitorSSE]:
    async with http.stream("GET", f"{API}/eventos") as resposta:
        assert resposta.status_code == 200
        yield LeitorSSE(resposta)


@pytest.fixture
def pessoas(novo_usuario: Callable[..., int]) -> Callable[[], dict[str, int]]:
    """Cria as contas (chamar depois de `no_ar`, com as migrações já aplicadas)."""

    def _criar() -> dict[str, int]:
        return {
            "ana": novo_usuario("cliente", email="ana@exemplo.com", nome="Ana Souza"),
            "bia": novo_usuario("cliente", email="bia@exemplo.com", nome="Bia Lima"),
            "operador": novo_usuario("operador", email="operador@exemplo.com"),
            "admin": novo_usuario("admin", email="admin@exemplo.com"),
        }

    return _criar


async def agendar_e_chegar(
    cliente: httpx.AsyncClient, operador: httpx.AsyncClient, placa: str
) -> int:
    resposta = await cliente.post(
        f"{API}/atendimentos",
        json={
            "servico_id": 1,
            "data": "2027-03-10",
            "horario": "09:30",
            "placa": placa,
            "modelo": "Onix",
            "avisar_whatsapp": False,
        },
    )
    assert resposta.status_code == 201, resposta.text
    atendimento_id = resposta.json()["id"]
    resposta = await operador.patch(
        f"{API}/atendimentos/{atendimento_id}/status", json={"status": "aguardando"}
    )
    assert resposta.status_code == 200, resposta.text
    return atendimento_id


def executar(banco: str, sql: str, *parametros: object) -> None:
    con = conectar_banco(banco)
    try:
        with con:
            con.execute(sql, parametros)
    finally:
        con.close()


@pytest.mark.anyio
async def test_conecta_com_retry_cabecalhos_e_o_estado_inicial_do_cliente(
    app: Any, pessoas: Callable[[], dict[str, int]]
) -> None:
    async with no_ar(app):
        pessoas()
        async with (
            logado(app, "ana@exemplo.com") as ana,
            ana.stream("GET", f"{API}/eventos") as resposta,
        ):
            assert resposta.headers["content-type"].startswith("text/event-stream")
            assert resposta.headers["cache-control"] == "no-cache"
            assert resposta.headers["x-accel-buffering"] == "no"
            # O middleware dos cabeçalhos de segurança não segura o fluxo (estado chega abaixo).
            assert resposta.headers["x-content-type-options"] == "nosniff"
            assert "content-encoding" not in resposta.headers
            leitor = LeitorSSE(resposta)

            assert (await leitor.proximo()).dados == 3000  # type: ignore[union-attr]
            estado = await leitor.proximo()

            assert estado is not None and estado.evento == "estado"
            assert estado.dados == {
                "fila": {"visao": "cliente", "meu": None, "previsao_ativa": False},
                "mensagens": [],
            }


@pytest.mark.anyio
async def test_sem_sessao_da_401(app: Any) -> None:
    async with (
        no_ar(app),
        httpx.AsyncClient(transport=TransporteComStreaming(app), base_url="http://t") as http,
    ):
        resposta = await http.get(f"{API}/eventos")

    assert resposta.status_code == 401


@pytest.mark.anyio
async def test_operador_recebe_a_fila_completa_no_formato_do_get_fila(
    app: Any, pessoas: Callable[[], dict[str, int]]
) -> None:
    async with no_ar(app):
        pessoas()
        async with (
            logado(app, "ana@exemplo.com") as ana,
            logado(app, "operador@exemplo.com") as operador,
            ouvindo(operador) as leitor,
        ):
            await leitor.ate("estado")
            await agendar_e_chegar(ana, operador, "ABC1D23")

            fila = await leitor.ate("fila")
            while not fila.dados["ordem"]:  # o aviso do agendamento chega antes do check-in
                fila = await leitor.ate("fila")

            assert fila.dados == (await operador.get(f"{API}/fila")).json()
            assert fila.dados["visao"] == "equipe"
            assert fila.dados["ordem"][0]["atendimento"]["placa"] == "ABC1D23"


@pytest.mark.anyio
async def test_cliente_a_nunca_recebe_dados_nem_mensagens_do_cliente_b(
    app: Any, pessoas: Callable[[], dict[str, int]]
) -> None:
    async with no_ar(app):
        pessoas()
        async with (
            logado(app, "ana@exemplo.com") as ana,
            logado(app, "bia@exemplo.com") as bia,
            logado(app, "operador@exemplo.com") as operador,
            ouvindo(ana) as da_ana,
            ouvindo(bia) as da_bia,
        ):
            await da_ana.ate("estado")
            await da_bia.ate("estado")
            await agendar_e_chegar(bia, operador, "BIA2B22")

            assert (await operador.post(f"{API}/fila/proximo", json={})).status_code == 200

            mensagem = await da_bia.ate("mensagem")
            assert mensagem.dados["texto"].startswith("Olá, Bia Lima!")
            # A Ana recebe os avisos da fila, mas só com a própria visão (sem pedido).
            fila = await da_ana.ate("fila")
            assert fila.dados == {"visao": "cliente", "meu": None, "previsao_ativa": False}
            await asyncio.sleep(0.2)  # dá tempo de qualquer evento a mais chegar
            with pytest.raises(TimeoutError):
                while True:
                    recebido = await da_ana.proximo(prazo=0.3)
                    assert recebido is not None and recebido.evento == "fila"
            assert "BIA2B22" not in da_ana.texto_bruto
            assert "Bia" not in da_ana.texto_bruto
            assert "event: mensagem" not in da_ana.texto_bruto


@pytest.mark.anyio
async def test_cliente_recebe_a_propria_posicao_e_a_mensagem_retirada_no_desfazer(
    app: Any, pessoas: Callable[[], dict[str, int]]
) -> None:
    async with no_ar(app):
        pessoas()
        async with (
            logado(app, "ana@exemplo.com") as ana,
            logado(app, "operador@exemplo.com") as operador,
            ouvindo(ana) as leitor,
        ):
            await leitor.ate("estado")
            atendimento_id = await agendar_e_chegar(ana, operador, "ABC1D23")
            fila = await leitor.ate("fila")
            while fila.dados["meu"]["status"] != "aguardando":
                fila = await leitor.ate("fila")
            assert fila.dados["meu"]["posicao"] == 1

            await operador.post(f"{API}/fila/proximo", json={})
            mensagem = await leitor.ate("mensagem")
            await operador.patch(
                f"{API}/atendimentos/{atendimento_id}/status", json={"status": "aguardando"}
            )

            retirada = await leitor.ate("mensagem_retirada")
            # A mesma mensagem, no formato de retirada: sem o texto original nem o PIX.
            assert retirada.dados == {
                "id": mensagem.dados["id"],
                "atendimento_id": atendimento_id,
                "tipo": "iniciou",
                "criado_em": mensagem.dados["criado_em"],
                "com_pix": mensagem.dados["com_pix"],
                "texto": None,
                "pix": None,
                "retirada": True,
            }


@pytest.mark.anyio
async def test_entrega_chega_ao_dono_na_hora_e_o_desfazer_a_retira(
    app: Any, pessoas: Callable[[], dict[str, int]]
) -> None:
    async with no_ar(app):
        pessoas()
        async with (
            logado(app, "ana@exemplo.com") as ana,
            logado(app, "operador@exemplo.com") as operador,
        ):
            atendimento_id = await agendar_e_chegar(ana, operador, "ABC1D23")
            await operador.post(f"{API}/fila/proximo", json={})
            caminho = f"{API}/atendimentos/{atendimento_id}/status"
            await operador.patch(caminho, json={"status": "concluido"})

            async with ouvindo(ana) as leitor:
                await leitor.ate("estado")
                resposta = await operador.patch(
                    caminho, json={"status": "entregue", "forma_pagamento": "pix"}
                )
                assert resposta.status_code == 200, resposta.text

                mensagem = await leitor.ate("mensagem")
                assert mensagem.dados["tipo"] == "entrega"
                assert mensagem.dados["texto"].startswith("Olá, Ana Souza! 🚗✨")

                await operador.patch(caminho, json={"status": "concluido"})
                retirada = await leitor.ate("mensagem_retirada")
                assert (retirada.dados["id"], retirada.dados["retirada"]) == (
                    mensagem.dados["id"],
                    True,
                )

            # Reconectando depois da entrega, o chat do atendimento entregue continua no estado.
            await operador.patch(caminho, json={"status": "entregue", "forma_pagamento": "debito"})
            async with ouvindo(ana) as leitor:
                estado = await leitor.ate("estado")
            assert [m["tipo"] for m in estado.dados["mensagens"]] == [
                "iniciou",
                "concluiu",
                "entrega",
                "entrega",
            ]


@pytest.mark.anyio
async def test_reconectar_traz_o_historico_do_chat_no_estado(
    app: Any, pessoas: Callable[[], dict[str, int]]
) -> None:
    async with no_ar(app):
        pessoas()
        async with (
            logado(app, "ana@exemplo.com") as ana,
            logado(app, "operador@exemplo.com") as operador,
        ):
            await agendar_e_chegar(ana, operador, "ABC1D23")
            await operador.post(f"{API}/fila/proximo", json={})

            async with ouvindo(ana) as leitor:
                estado = await leitor.ate("estado")

            assert [m["tipo"] for m in estado.dados["mensagens"]] == ["iniciou"]
            assert estado.dados["fila"]["meu"]["status"] == "em_lavagem"


@pytest.mark.anyio
async def test_ping_a_cada_intervalo_sem_eventos(
    app: Any, pessoas: Callable[[], dict[str, int]]
) -> None:
    async with no_ar(app):
        pessoas()
        app.state.hub.intervalo_ping = 0.05
        async with logado(app, "ana@exemplo.com") as ana, ouvindo(ana) as leitor:
            await leitor.ate("estado")

            assert (await leitor.proximo()).evento == "ping"  # type: ignore[union-attr]
            # Um evento de verdade (o navegador não repassa comentários ao front).
            assert "event: ping\ndata: {}\n\n" in leitor.texto_bruto


@pytest.mark.anyio
async def test_sessao_expirada_encerra_a_conexao(
    app: Any, pessoas: Callable[[], dict[str, int]], banco_temporario: str
) -> None:
    async with no_ar(app):
        pessoas()
        app.state.hub.intervalo_ping = 0.05
        async with logado(app, "ana@exemplo.com") as ana, ouvindo(ana) as leitor:
            await leitor.ate("estado")

            executar(banco_temporario, "UPDATE sessoes SET expira_em = '2000-01-01T00:00:00+00:00'")

            while (evento := await leitor.proximo()) is not None:
                assert evento.evento == "ping"
            assert app.state.hub.conexoes == 0


@pytest.mark.anyio
async def test_usuario_desativado_tem_a_conexao_encerrada_na_hora(
    app: Any, pessoas: Callable[[], dict[str, int]]
) -> None:
    async with no_ar(app):
        ids = pessoas()
        async with (
            logado(app, "ana@exemplo.com") as ana,
            logado(app, "admin@exemplo.com") as admin,
            ouvindo(ana) as leitor,
        ):
            await leitor.ate("estado")

            resposta = await admin.patch(f"{API}/usuarios/{ids['ana']}", json={"ativo": False})

            assert resposta.status_code == 200
            assert await leitor.proximo() is None


@pytest.mark.anyio
async def test_logout_encerra_a_conexao_daquela_sessao(
    app: Any, pessoas: Callable[[], dict[str, int]]
) -> None:
    async with no_ar(app):
        pessoas()
        async with logado(app, "ana@exemplo.com") as ana, ouvindo(ana) as leitor:
            await leitor.ate("estado")

            assert (await ana.delete(f"{API}/sessoes/atual")).status_code == 204

            assert await leitor.proximo() is None


@pytest.mark.anyio
async def test_desconectar_tira_a_conexao_do_hub(
    app: Any, pessoas: Callable[[], dict[str, int]]
) -> None:
    async with no_ar(app):
        pessoas()
        async with logado(app, "ana@exemplo.com") as ana:
            async with ouvindo(ana) as leitor:
                await leitor.ate("estado")
                assert app.state.hub.conexoes == 1

            for _ in range(50):
                if app.state.hub.conexoes == 0:
                    break
                await asyncio.sleep(0.02)
            assert app.state.hub.conexoes == 0
