"""Página pública de acompanhamento: GET /acompanhar/{token} e o SSE do token.

Relógio fixo: quarta, 10/03/2027, 09:00 em Recife. Serviço 1 = Lavagem simples (R$ 30,00).
"""

import asyncio
from collections.abc import Callable
from typing import Any

import httpx2 as httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.core.relogio import agora
from app.main import criar_app
from app.modulos.acompanhamento.servico import BYTES_DO_TOKEN, gerar_token
from tests.apoio_whatsapp import API, ana_na_fila, como, criar_pessoas, iniciar, mudar_status
from tests.conftest import Linha, Relogio, conectar_banco
from tests.sse import LeitorSSE, TransporteComStreaming
from tests.test_tempo_real import MOMENTO, agendar_e_chegar, logado, no_ar

Consultar = Callable[..., list[Linha]]

CAMPOS_PERMITIDOS = {
    "primeiro_nome",
    "veiculo",
    "tipo_lavagem",
    "status",
    "posicao",
    "previsao_ativa",
    "previsto",
    "minutos_restantes",
    "atrasado",
    "chegada_em",
    "iniciado_em",
    "concluido_em",
}


@pytest.fixture
def pessoas(cliente: TestClient, novo_usuario: Callable[..., int], relogio: Relogio) -> TestClient:
    criar_pessoas(novo_usuario)
    return cliente


def token_de(consultar: Consultar, atendimento_id: int) -> str:
    return consultar("SELECT token_acompanhamento FROM atendimentos WHERE id = %s", atendimento_id)[
        0
    ]["token_acompanhamento"]


def acompanhar(http: TestClient, token: str) -> Any:
    http.cookies.clear()  # público: nada de sessão
    return http.get(f"{API}/acompanhar/{token}")


# --- Token ---------------------------------------------------------------------------------


def test_token_e_criado_no_check_in_e_nao_antes(pessoas: TestClient, consultar: Consultar) -> None:
    resposta = como(pessoas, "ana").post(
        f"{API}/atendimentos",
        json={
            "servico_id": 1,
            "data": "2027-03-10",
            "horario": "09:30",
            "placa": "ABC1D23",
            "modelo": "Onix",
        },
    )
    atendimento_id = resposta.json()["id"]
    assert token_de(consultar, atendimento_id) is None

    mudar_status(pessoas, atendimento_id, "aguardando")

    assert len(token_de(consultar, atendimento_id)) >= 22


def test_balcao_ganha_token_no_cadastro(pessoas: TestClient, consultar: Consultar) -> None:
    resposta = como(pessoas, "operador").post(
        f"{API}/atendimentos",
        json={"nome": "Caio Reis", "placa": "XYZ9A88", "modelo": "Gol", "servico_id": 1},
    )

    assert len(token_de(consultar, resposta.json()["id"])) >= 22


def test_desfazer_o_check_in_mantem_o_token(pessoas: TestClient, consultar: Consultar) -> None:
    atendimento_id = ana_na_fila(pessoas)
    antes = token_de(consultar, atendimento_id)

    assert mudar_status(pessoas, atendimento_id, "agendado").status_code == 200
    assert mudar_status(pessoas, atendimento_id, "aguardando").status_code == 200

    assert token_de(consultar, atendimento_id) == antes


def test_tokens_sao_unicos_e_tem_o_tamanho_minimo() -> None:
    tokens = {gerar_token() for _ in range(2000)}

    assert len(tokens) == 2000
    assert BYTES_DO_TOKEN >= 16
    assert all(len(t) >= 22 for t in tokens)  # 16 bytes em base64url


def test_o_banco_recusa_token_repetido(pessoas: TestClient, banco_temporario: str) -> None:
    ana_na_fila(pessoas)
    con = conectar_banco(banco_temporario)
    try:
        token = con.execute("SELECT token_acompanhamento FROM atendimentos").fetchone()[
            "token_acompanhamento"
        ]
        with pytest.raises(psycopg.errors.UniqueViolation):
            con.execute(
                "INSERT INTO atendimentos (origem, criado_por_id, nome_cliente, placa, modelo, "
                "servico_id, servico_nome, preco_centavos, data_agendada, status, chegada_em, "
                "cliente_novo, criado_em, atualizado_em, token_acompanhamento) VALUES "
                "('balcao', 2, 'X', 'AAA1A11', 'Gol', 1, 'S', 1, '2027-03-10', 'aguardando', "
                "'2027-03-10T12:00:00+00:00', TRUE, now(), now(), %s)",
                (token,),
            )
    finally:
        con.close()


# --- GET /acompanhar/{token} ---------------------------------------------------------------


def test_token_valido_traz_so_os_campos_permitidos(
    pessoas: TestClient, consultar: Consultar
) -> None:
    atendimento_id = ana_na_fila(pessoas)

    resposta = acompanhar(pessoas, token_de(consultar, atendimento_id))

    assert resposta.status_code == 200
    corpo = resposta.json()
    assert set(corpo) == CAMPOS_PERMITIDOS
    assert corpo["primeiro_nome"] == "Ana"
    assert corpo["veiculo"] == "Onix (ABC1D23)"
    assert corpo["tipo_lavagem"] == "Lavagem simples"
    assert (corpo["status"], corpo["posicao"]) == ("aguardando", 1)
    assert corpo["chegada_em"] == "2027-03-10T12:00:00+00:00"
    assert resposta.headers["cache-control"] == "no-store"
    # Só o da rota: o padrão do middleware de segurança não é acrescentado por cima.
    assert resposta.headers.get_list("referrer-policy") == ["no-referrer"]


def test_resposta_nunca_traz_contato_valores_nem_outros_clientes(
    pessoas: TestClient, consultar: Consultar
) -> None:
    como(pessoas, "operador").post(
        f"{API}/atendimentos",
        json={
            "nome": "Caio Reis",
            "placa": "XYZ9A88",
            "modelo": "Gol",
            "servico_id": 2,
            "celular": "(81) 97777-6666",
            "consentimento_whatsapp": True,
        },
    )
    atendimento_id = ana_na_fila(pessoas)

    texto = acompanhar(pessoas, token_de(consultar, atendimento_id)).text

    for proibido in (
        "99999",  # celular da Ana
        "5581",
        "ana@exemplo.com",
        "3000",  # preço em centavos
        "30,00",
        "preco",
        "valor",
        "forma_pagamento",
        "celular",
        "email",
        "Caio",
        "XYZ9A88",
        "Souza",  # só o primeiro nome
    ):
        assert proibido not in texto, proibido


def test_posicao_previsao_e_horarios_acompanham_o_status(
    pessoas: TestClient, consultar: Consultar, configurar: Callable[..., None], relogio: Relogio
) -> None:
    configurar(previsao_ativa="1")
    atendimento_id = ana_na_fila(pessoas)
    token = token_de(consultar, atendimento_id)
    iniciar(pessoas)

    lavando = acompanhar(pessoas, token).json()
    assert (lavando["status"], lavando["posicao"]) == ("em_lavagem", None)
    assert lavando["previsao_ativa"] is True
    assert lavando["previsto"] == "2027-03-10T12:30:00+00:00"
    assert lavando["minutos_restantes"] == 30
    assert lavando["iniciado_em"] == "2027-03-10T12:00:00+00:00"

    relogio.avancar(20)
    mudar_status(pessoas, atendimento_id, "concluido")
    pronto = acompanhar(pessoas, token).json()
    assert pronto["status"] == "concluido"
    assert pronto["previsto"] is None
    assert pronto["concluido_em"] == "2027-03-10T12:20:00+00:00"


@pytest.mark.parametrize(
    "token",
    ["nao-existe-mas-tem-o-formato", "curto", "com espaço e acento ção", "a" * 200],
)
def test_token_invalido_da_404_generico(pessoas: TestClient, token: str) -> None:
    resposta = acompanhar(pessoas, token)

    assert resposta.status_code == 404
    assert resposta.json() == {
        "erro": {
            "codigo": "nao_encontrado",
            "mensagem": "Este link de acompanhamento não existe ou já expirou",
        }
    }


def test_link_expira_24h_depois_da_entrega(
    pessoas: TestClient, consultar: Consultar, relogio: Relogio
) -> None:
    atendimento_id = ana_na_fila(pessoas)
    token = token_de(consultar, atendimento_id)
    iniciar(pessoas)
    mudar_status(pessoas, atendimento_id, "concluido")
    mudar_status(pessoas, atendimento_id, "entregue", forma_pagamento="pix")

    relogio.avancar(24 * 60)
    assert acompanhar(pessoas, token).json()["status"] == "entregue"

    relogio.avancar(1)
    expirado = acompanhar(pessoas, token)
    assert expirado.status_code == 404
    assert expirado.json()["erro"]["codigo"] == "nao_encontrado"


def test_link_expira_24h_depois_do_cancelamento(
    pessoas: TestClient, consultar: Consultar, relogio: Relogio
) -> None:
    atendimento_id = ana_na_fila(pessoas)
    token = token_de(consultar, atendimento_id)
    mudar_status(pessoas, atendimento_id, "cancelado")

    relogio.avancar(24 * 60 + 1)

    assert acompanhar(pessoas, token).status_code == 404


def test_varredura_de_tokens_e_barrada_por_ip(pessoas: TestClient, consultar: Consultar) -> None:
    atendimento_id = ana_na_fila(pessoas)
    token = token_de(consultar, atendimento_id)

    respostas = [acompanhar(pessoas, gerar_token()).status_code for _ in range(21)]

    assert respostas[:20] == [404] * 20
    assert respostas[20] == 429
    bloqueado = acompanhar(pessoas, token)  # nem o token certo passa durante o bloqueio
    assert bloqueado.status_code == 429
    assert int(bloqueado.headers["retry-after"]) > 0


def test_limite_de_requisicoes_por_minuto(pessoas: TestClient, consultar: Consultar) -> None:
    token = token_de(consultar, ana_na_fila(pessoas))

    respostas = [acompanhar(pessoas, token).status_code for _ in range(61)]

    assert respostas[:60] == [200] * 60
    assert respostas[60] == 429


# --- SSE filtrado pelo token ---------------------------------------------------------------


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def app() -> Any:
    aplicacao = criar_app()
    aplicacao.dependency_overrides[agora] = lambda: MOMENTO
    return aplicacao


@pytest.mark.anyio
async def test_sse_do_token_so_recebe_aquele_atendimento(
    app: Any, novo_usuario: Callable[..., int], consultar: Consultar
) -> None:
    async with no_ar(app):
        novo_usuario("cliente", email="ana@exemplo.com", nome="Ana Souza")
        novo_usuario("cliente", email="bia@exemplo.com", nome="Bia Lima")
        novo_usuario("operador", email="operador@exemplo.com")
        async with (
            logado(app, "ana@exemplo.com") as ana,
            logado(app, "bia@exemplo.com") as bia,
            logado(app, "operador@exemplo.com") as operador,
            httpx.AsyncClient(transport=TransporteComStreaming(app), base_url="http://t") as anon,
        ):
            da_ana = await agendar_e_chegar(ana, operador, "ANA1A11")
            await agendar_e_chegar(bia, operador, "BIA2B22")
            token = token_de(consultar, da_ana)

            async with anon.stream("GET", f"{API}/acompanhar/{token}/eventos") as resposta:
                assert resposta.status_code == 200
                assert resposta.headers["content-type"].startswith("text/event-stream")
                leitor = LeitorSSE(resposta)
                inicial = await leitor.ate("acompanhamento")
                assert (inicial.dados["status"], inicial.dados["posicao"]) == ("aguardando", 1)

                assert (await operador.post(f"{API}/fila/proximo", json={})).status_code == 200

                mudou = await leitor.ate("acompanhamento")
                assert mudou.dados["status"] == "em_lavagem"
                await asyncio.sleep(0.2)
                assert "BIA2B22" not in leitor.texto_bruto
                assert "Bia" not in leitor.texto_bruto
                assert "event: fila" not in leitor.texto_bruto
                assert "event: mensagem" not in leitor.texto_bruto


@pytest.mark.anyio
async def test_sse_com_token_invalido_da_404(app: Any) -> None:
    async with (
        no_ar(app),
        httpx.AsyncClient(transport=TransporteComStreaming(app), base_url="http://t") as anon,
    ):
        resposta = await anon.get(f"{API}/acompanhar/{gerar_token()}/eventos")

    assert resposta.status_code == 404
