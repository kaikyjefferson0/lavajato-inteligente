"""Apoio dos testes do SSE: um ASGITransport que entrega o corpo aos pedaços.

O `httpx2.ASGITransport` junta o corpo inteiro antes de devolver a resposta, e um SSE não
termina: o teste ficaria parado. Este transporte roda o app numa tarefa, devolve a resposta assim
que os cabeçalhos chegam e entrega cada pedaço do corpo na hora. Fechar a resposta manda
`http.disconnect` ao app, como o navegador ao fechar a aba.
"""

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx2 as httpx


class _Corpo(httpx.AsyncByteStream):
    def __init__(
        self, partes: asyncio.Queue[bytes | None], desconectar: asyncio.Event, tarefa: Any
    ) -> None:
        self._partes = partes
        self._desconectar = desconectar
        self._tarefa = tarefa

    async def __aiter__(self) -> AsyncIterator[bytes]:
        while (parte := await self._partes.get()) is not None:
            yield parte

    async def aclose(self) -> None:
        self._desconectar.set()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(self._tarefa, 5)


class TransporteComStreaming(httpx.AsyncBaseTransport):
    def __init__(self, app: Any) -> None:
        self.app = app

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        corpo_pedido = b"".join([parte async for parte in request.stream])  # type: ignore[union-attr]
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": request.method,
            "headers": [(k.lower(), v) for k, v in request.headers.raw],
            "scheme": request.url.scheme,
            "path": request.url.path,
            "raw_path": request.url.raw_path.split(b"?")[0],
            "query_string": request.url.query,
            "server": (request.url.host, request.url.port),
            "client": ("127.0.0.1", 123),
            "root_path": "",
        }
        partes: asyncio.Queue[bytes | None] = asyncio.Queue()
        desconectar = asyncio.Event()
        comecou = asyncio.Event()
        resposta: dict[str, Any] = {}
        pedido_lido = False

        async def receive() -> dict[str, Any]:
            nonlocal pedido_lido
            if not pedido_lido:
                pedido_lido = True
                return {"type": "http.request", "body": corpo_pedido, "more_body": False}
            await desconectar.wait()
            return {"type": "http.disconnect"}

        async def send(mensagem: dict[str, Any]) -> None:
            if mensagem["type"] == "http.response.start":
                resposta["status"] = mensagem["status"]
                resposta["headers"] = mensagem.get("headers", [])
                comecou.set()
            elif mensagem["type"] == "http.response.body":
                if mensagem.get("body"):
                    partes.put_nowait(mensagem["body"])
                if not mensagem.get("more_body", False):
                    partes.put_nowait(None)

        async def rodar() -> None:
            try:
                await self.app(scope, receive, send)
            finally:
                partes.put_nowait(None)

        tarefa = asyncio.create_task(rodar())
        espera = asyncio.create_task(comecou.wait())
        await asyncio.wait({tarefa, espera}, return_when=asyncio.FIRST_COMPLETED)
        if not comecou.is_set():
            espera.cancel()
            tarefa.result()  # propaga o erro do app
            raise RuntimeError("O app terminou sem responder")
        return httpx.Response(
            resposta["status"],
            headers=resposta["headers"],
            stream=_Corpo(partes, desconectar, tarefa),
        )


@dataclass
class EventoSSE:
    evento: str  # "retry" ou o nome do `event:` ("ping" também se vier como comentário)
    dados: Any


class LeitorSSE:
    """Lê os eventos de uma resposta SSE aberta, um de cada vez, com prazo."""

    def __init__(self, resposta: httpx.Response) -> None:
        self._pedacos = resposta.aiter_text()
        self._buffer = ""
        self.texto_bruto = ""  # tudo que chegou, para conferir o que NÃO pode aparecer

    async def proximo(self, prazo: float = 5) -> EventoSSE | None:
        """O próximo evento, ou None quando o servidor fechou a conexão."""
        async with asyncio.timeout(prazo):
            while "\n\n" not in self._buffer:
                try:
                    pedaco = await anext(self._pedacos)
                except StopAsyncIteration:
                    return None
                self._buffer += pedaco
                self.texto_bruto += pedaco
        bloco, self._buffer = self._buffer.split("\n\n", 1)
        if bloco.startswith(":"):
            return EventoSSE("ping", bloco[1:].strip())
        campos: dict[str, str] = {}
        for linha in bloco.split("\n"):
            nome, _, valor = linha.partition(": ")
            campos[nome] = valor
        if "retry" in campos:
            return EventoSSE("retry", int(campos["retry"]))
        return EventoSSE(campos["event"], json.loads(campos["data"]))

    async def ate(self, evento: str, prazo: float = 5) -> EventoSSE:
        """Pula os eventos até chegar um `evento` (falha se a conexão fechar antes)."""
        while True:
            recebido = await self.proximo(prazo)
            assert recebido is not None, f"a conexão fechou antes de {evento!r}"
            if recebido.evento == evento:
                return recebido
