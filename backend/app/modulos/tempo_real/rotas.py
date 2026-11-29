"""GET /eventos: o SSE (seção 11). Logado, qualquer papel; autenticação pelo cookie de sessão.

O fluxo de uma conexão:

1. `retry: 3000` (o navegador reconecta 3 s depois de cair);
2. `event: estado` com a visão inicial daquele usuário, lida numa thread com conexão curta;
3. os avisos do hub (`fila`, `mensagem`, `mensagem_retirada`), cada um com a visão da conexão;
4. a cada `intervalo_ping` (20 s) sem nada, confere a sessão e manda o evento `ping`
   (um evento de verdade, não um comentário: o navegador só repassa eventos ao front, que usa o
   ping para perceber uma conexão que morreu calada).
   Sessão vencida, apagada ou usuário desativado → a conexão é encerrada.

Desconexão: o Starlette cancela o gerador quando o navegador fecha, e o `finally` tira a
conexão do hub. Sem GZip (o middleware seguraria os eventos no buffer).
"""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import anyio
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.core.relogio import AgoraDep
from app.modulos.autenticacao.dependencias import UsuarioLogadoDep
from app.modulos.tempo_real.dependencias import HubDep
from app.modulos.tempo_real.estado import estado_inicial, sessao_ainda_vale
from app.modulos.tempo_real.hub import FIM

router = APIRouter(tags=["tempo real"])

CABECALHOS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def formatar(evento: str, dados: Any) -> str:
    """Um evento SSE. O JSON sai numa linha só (sem quebras), então um `data:` basta."""
    return f"event: {evento}\ndata: {json.dumps(dados, ensure_ascii=False)}\n\n"


@router.get(
    "/eventos",
    summary="Tempo real (SSE): estado inicial, avisos da fila e mensagens do bot",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def eventos(
    request: Request, usuario: UsuarioLogadoDep, hub: HubDep, agora: AgoraDep
) -> StreamingResponse:
    """Cliente: só o próprio atendimento (posição, previsão e mensagens). Operador e admin: a
    fila inteira, no mesmo formato do GET /fila."""

    async def fluxo() -> AsyncIterator[str]:
        # Inscreve antes de ler o estado: um aviso que chegar durante a leitura não se perde.
        inscricao = hub.inscrever(usuario.id, usuario.papel, usuario.sessao_id)
        try:
            yield "retry: 3000\n\n"
            estado = await anyio.to_thread.run_sync(
                estado_inicial, usuario.id, usuario.papel, agora
            )
            yield formatar("estado", estado)
            while True:
                try:
                    evento = await asyncio.wait_for(inscricao.fila.get(), hub.intervalo_ping)
                except TimeoutError:
                    if not await anyio.to_thread.run_sync(sessao_ainda_vale, usuario.sessao_id):
                        return
                    yield "event: ping\ndata: {}\n\n"
                    continue
                if evento is FIM:
                    return
                yield formatar(*evento)
        finally:
            hub.desinscrever(inscricao)

    return StreamingResponse(fluxo(), media_type="text/event-stream", headers=CABECALHOS)
