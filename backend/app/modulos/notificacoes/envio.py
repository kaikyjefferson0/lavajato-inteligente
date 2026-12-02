"""Envio das notificações `pendente`, em segundo plano, depois do commit (seção 12).

Roda no `BackgroundTasks` da rota que mudou o status: a resposta do operador já saiu, e o envio
continua no mesmo processo (o único worker, por causa do hub do SSE). As leituras e escritas no
banco vão para uma thread, com conexão própria e curta; a chamada à Meta é assíncrona (httpx2).

- Até 3 novas tentativas (esperas de 2 s, 10 s e 30 s) para 429, 5xx, timeout e rede.
- Erro definitivo (outros 4xx, inclusive o 131031): `falhou` na hora, com o código e a mensagem.
- Destino: o wa_id já conhecido do número (`whatsapp_contatos`), senão o telefone cadastrado. O
  wa_id devolvido em `contacts` é guardado para os envios seguintes.
- Na subida, as `pendente` criadas há menos de 1 h voltam para o envio (o processo pode ter
  caído no meio).
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import anyio

from app.core.banco import Conexao, abrir_conexao, transacao
from app.core.config import settings
from app.modulos.autenticacao.repositorio import iso
from app.modulos.notificacoes import templates
from app.modulos.notificacoes.provedores import ProvedorWhatsApp, Resultado
from app.modulos.tempo_real.hub import Hub

logger = logging.getLogger(__name__)

ESPERAS: tuple[float, ...] = (2.0, 10.0, 30.0)
JANELA_DE_REPROCESSO = timedelta(hours=1)


def _agora() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def destino(conexao: Conexao, telefone: str) -> str:
    linha = conexao.execute(
        "SELECT wa_id FROM whatsapp_contatos WHERE telefone = ?", (telefone,)
    ).fetchone()
    return linha["wa_id"] if linha is not None else telefone


def guardar_wa_id(conexao: Conexao, telefone: str, wa_id: str, agora: datetime) -> None:
    conexao.execute(
        "INSERT INTO whatsapp_contatos (telefone, wa_id, atualizado_em) VALUES (?, ?, ?) "
        "ON CONFLICT(telefone) DO UPDATE SET wa_id = excluded.wa_id, "
        "atualizado_em = excluded.atualizado_em WHERE whatsapp_contatos.wa_id <> excluded.wa_id",
        (telefone, wa_id, iso(agora)),
    )


def _preparar(notificacao_id: int) -> dict[str, Any] | None:
    """O payload, se a notificação ainda está `pendente` (desfazer pode tê-la ignorado)."""
    conexao = abrir_conexao()
    try:
        linha = conexao.execute(
            "SELECT * FROM notificacoes WHERE id = ?", (notificacao_id,)
        ).fetchone()
        if linha is None or linha["status"] != "pendente" or not linha["telefone"]:
            return None
        return templates.payload(
            destino(conexao, linha["telefone"]),
            linha["template"],
            settings.WHATSAPP_IDIOMA,
            json.loads(linha["parametros"]),
        )
    finally:
        conexao.close()


def _gravar(notificacao_id: int, resultado: Resultado, ultima: bool) -> None:
    """Grava o desfecho de uma tentativa. Temporário com tentativas sobrando: continua
    `pendente`, com o erro anotado."""
    agora = _agora()
    if resultado.desfecho in ("registrada", "enviada"):
        status = resultado.desfecho
    elif resultado.desfecho == "temporario" and not ultima:
        status = "pendente"
    else:
        status = "falhou"
    conexao = abrir_conexao()
    try:
        with transacao(conexao):
            conexao.execute(
                "UPDATE notificacoes SET status = ?, wamid = COALESCE(?, wamid), "
                "tentativas = tentativas + 1, erro_codigo = ?, erro = ?, atualizado_em = ? "
                "WHERE id = ? AND status = 'pendente'",
                (
                    status,
                    resultado.wamid,
                    resultado.erro_codigo,
                    resultado.erro,
                    iso(agora),
                    notificacao_id,
                ),
            )
            if resultado.wa_id:
                linha = conexao.execute(
                    "SELECT telefone FROM notificacoes WHERE id = ?", (notificacao_id,)
                ).fetchone()
                if linha is not None and linha["telefone"]:
                    guardar_wa_id(conexao, linha["telefone"], resultado.wa_id, agora)
    finally:
        conexao.close()


def _pendentes_recentes(agora: datetime) -> list[int]:
    conexao = abrir_conexao()
    try:
        linhas = conexao.execute(
            "SELECT id FROM notificacoes WHERE status = 'pendente' AND criado_em >= ? ORDER BY id",
            (iso(agora - JANELA_DE_REPROCESSO),),
        ).fetchall()
        return [linha["id"] for linha in linhas]
    finally:
        conexao.close()


class Despachante:
    """Envia as notificações. Vive em `app.state.whatsapp`, criado com a aplicação."""

    def __init__(
        self,
        provedor: ProvedorWhatsApp,
        hub: Hub,
        esperas: Sequence[float] = ESPERAS,
        dormir: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.provedor = provedor
        self.hub = hub
        self.esperas = tuple(esperas)
        self.dormir = dormir

    @property
    def modo(self) -> str:
        return self.provedor.modo

    async def processar(self, ids: Sequence[int]) -> None:
        for notificacao_id in ids:
            try:
                await self._enviar(notificacao_id)
            except Exception:
                # Um erro inesperado não derruba os outros envios; a linha fica `pendente` e
                # volta na próxima subida (dentro de 1 h).
                logger.exception("Falha inesperada ao enviar a notificação %s", notificacao_id)

    async def _enviar(self, notificacao_id: int) -> None:
        tentativas = 1 + len(self.esperas)
        for numero in range(tentativas):
            mensagem = await anyio.to_thread.run_sync(_preparar, notificacao_id)
            if mensagem is None:
                return
            resultado = await self.provedor.enviar(mensagem)
            ultima = numero == tentativas - 1
            await anyio.to_thread.run_sync(_gravar, notificacao_id, resultado, ultima)
            self.hub.publicar_fila(_agora())  # o card do operador mostra o status novo
            if resultado.desfecho != "temporario" or ultima:
                return
            await self.dormir(self.esperas[numero])

    async def reprocessar_pendentes(self) -> None:
        try:
            ids = await anyio.to_thread.run_sync(_pendentes_recentes, _agora())
        except Exception:
            # Banco fora do ar na subida: a API sobe mesmo assim (o /health/db mostra o
            # problema); as pendentes voltam na próxima subida.
            logger.exception("Não deu para ler as notificações pendentes na subida")
            return
        if ids:
            logger.info("Reenviando %d notificação(ões) pendente(s)", len(ids))
            await self.processar(ids)
