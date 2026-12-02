"""GET /acompanhar/{token} e GET /acompanhar/{token}/eventos: públicas, sem login.

A posse do link (token de 128 bits) é a autorização. Token com formato errado, desconhecido ou
expirado responde o mesmo 404 genérico, e cada 404 conta no limite por IP (varredura → 429).
"""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import anyio
from fastapi import APIRouter, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core.banco import abrir_conexao
from app.core.erros import ErroApp
from app.core.relogio import AgoraDep
from app.modulos.acompanhamento import servico
from app.modulos.acompanhamento.limite import LimiteDoAcompanhamento
from app.modulos.atendimentos.transicoes import Status
from app.modulos.autenticacao.dependencias import ConexaoDep
from app.modulos.fila.servico import montar_estado
from app.modulos.tempo_real.dependencias import HubDep
from app.modulos.tempo_real.hub import FIM
from app.modulos.tempo_real.rotas import CABECALHOS, formatar

router = APIRouter(prefix="/acompanhar", tags=["acompanhamento"])

_NAO_ENCONTRADO = ErroApp(
    404, "nao_encontrado", "Este link de acompanhamento não existe ou já expirou"
)


class Acompanhamento(BaseModel):
    """Só o que o cliente precisa para acompanhar o carro. Nada de contato nem valores."""

    primeiro_nome: str
    veiculo: str
    tipo_lavagem: str
    status: Status
    posicao: int | None  # só aguardando: 1 = o próximo a lavar
    previsao_ativa: bool
    previsto: str | None  # ISO UTC; só com a previsão ligada, na fila ou lavando
    minutos_restantes: int | None
    atrasado: bool | None
    chegada_em: str | None
    iniciado_em: str | None
    concluido_em: str | None


_CABECALHOS_PRIVADOS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def _ip(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


def _conferir_limite(request: Request) -> None:
    limite: LimiteDoAcompanhamento = request.app.state.limite_acompanhamento
    espera = limite.acessar(_ip(request), datetime.now(UTC))
    if espera:
        raise ErroApp(
            429,
            "muitas_tentativas",
            "Muitas tentativas. Espere um pouco e tente de novo",
            headers={"Retry-After": str(espera)},
        )


def _nao_encontrado(request: Request) -> ErroApp:
    limite: LimiteDoAcompanhamento = request.app.state.limite_acompanhamento
    limite.registrar_erro(_ip(request), datetime.now(UTC))
    return _NAO_ENCONTRADO


@router.get(
    "/{token}",
    response_model=Acompanhamento,
    summary="Acompanhar o pedido pelo link (público)",
    responses={404: {"description": "Link inválido ou expirado"}, 429: {"description": "Limite"}},
)
def ver(
    token: str, request: Request, response: Response, conexao: ConexaoDep, agora: AgoraDep
) -> Any:
    # O token está na URL: nada de cache compartilhado nem de Referer para outros sites.
    response.headers.update(_CABECALHOS_PRIVADOS)
    _conferir_limite(request)
    linha = servico.buscar(conexao, token, agora)
    if linha is None:
        raise _nao_encontrado(request)
    return servico.visao(linha, montar_estado(conexao, agora))


def _ler(token: str, agora: datetime) -> tuple[int, dict[str, Any]] | None:
    conexao = abrir_conexao()
    try:
        linha = servico.buscar(conexao, token, agora)
        if linha is None:
            return None
        return linha["id"], servico.visao(linha, montar_estado(conexao, agora))
    finally:
        conexao.close()


@router.get(
    "/{token}/eventos",
    summary="Tempo real do acompanhamento (SSE público, só aquele atendimento)",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}, 404: {"description": "Expirado"}},
)
async def eventos(token: str, request: Request, hub: HubDep, agora: AgoraDep) -> StreamingResponse:
    _conferir_limite(request)
    lido = await anyio.to_thread.run_sync(_ler, token, agora)
    if lido is None:
        raise _nao_encontrado(request)
    atendimento_id, inicial = lido

    async def fluxo() -> AsyncIterator[str]:
        inscricao = hub.inscrever_acompanhamento(atendimento_id)
        try:
            yield "retry: 3000\n\n"
            yield formatar("acompanhamento", inicial)
            while True:
                try:
                    evento = await asyncio.wait_for(inscricao.fila.get(), hub.intervalo_ping)
                except TimeoutError:
                    momento = datetime.now(UTC).replace(microsecond=0)
                    if await anyio.to_thread.run_sync(_ler, token, momento) is None:
                        return  # o link expirou com a página aberta
                    yield "event: ping\ndata: {}\n\n"
                    continue
                if evento is FIM:
                    return
                yield formatar(*evento)
        finally:
            hub.desinscrever(inscricao)

    return StreamingResponse(fluxo(), media_type="text/event-stream", headers=CABECALHOS)
