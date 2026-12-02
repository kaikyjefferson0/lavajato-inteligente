"""Hub de tempo real em memória (seção 11): uma `asyncio.Queue` por conexão SSE.

- **Exige 1 processo.** As conexões e os avisos vivem na memória deste processo: com 2 workers,
  um aviso publicado num não chegaria às conexões do outro. O Dockerfile já roda
  `uvicorn --workers 1`; escalar exigiria um Redis (ou similar) no lugar deste hub.
- `iniciar(loop)` roda no lifespan e guarda o loop do servidor. As rotas síncronas rodam em
  threads do pool, então publicam com `loop.call_soon_threadsafe`: `publicar_*` pode ser chamado
  de qualquer thread, e sempre DEPOIS do commit (o que foi avisado já está no banco).
- Um aviso de fila recalcula o estado UMA vez (numa thread, com conexão própria e curta) e cada
  conexão recebe a sua visão: o cliente só o próprio atendimento; operador e admin a fila
  inteira. Avisos que chegam enquanto um cálculo roda são juntados num só.
- Mensagens do bot vão só para as conexões do dono.
- A página pública de acompanhamento (/acompanhar/{token}) assina um atendimento só: a cada aviso
  recebe `event: acompanhamento` com a visão pública dele, e nada de outro cliente. Com o link
  expirado no meio do caminho, a conexão é encerrada.
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import anyio

logger = logging.getLogger(__name__)

type Evento = tuple[str, Any]  # (nome do evento SSE, dados em JSON)
type CalcularVisoes = Callable[[datetime], Callable[[int, str], dict[str, Any]]]
# (agora, ids dos atendimentos acompanhados) → visão pública de cada um; sem o id = expirou.
type CalcularAcompanhamentos = Callable[[datetime, frozenset[int]], dict[int, dict[str, Any]]]

FIM = ("__fim__", None)  # encerra a conexão (sessão encerrada, usuário desativado, desligando)


@dataclass(eq=False)
class Inscricao:
    """Uma conexão SSE aberta. Só o loop do servidor mexe na fila."""

    usuario_id: int
    papel: str
    sessao_id: int
    fila: asyncio.Queue[Evento] = field(default_factory=asyncio.Queue)
    atendimento_id: int | None = None  # só na página pública de acompanhamento


class Hub:
    def __init__(
        self,
        calcular_visoes: CalcularVisoes | None = None,
        calcular_acompanhamentos: CalcularAcompanhamentos | None = None,
    ) -> None:
        """`calcular_visoes(agora)` lê o banco uma vez e devolve `visao(usuario_id, papel)`."""
        self._calcular_visoes = calcular_visoes
        self._calcular_acompanhamentos = calcular_acompanhamentos
        self._loop: asyncio.AbstractEventLoop | None = None
        self._inscricoes: set[Inscricao] = set()
        self._avisos: asyncio.Queue[datetime] | None = None
        self._tarefa: asyncio.Task[None] | None = None
        self.intervalo_ping: float = 20.0  # segundos sem nada → ": ping" (e confere a sessão)

    # --- Ciclo de vida (lifespan) -------------------------------------------------------

    def iniciar(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._avisos = asyncio.Queue()
        if self._calcular_visoes is not None:
            self._tarefa = loop.create_task(self._distribuir_avisos())

    async def parar(self) -> None:
        """Encerra todas as conexões (o deploy não fica esperando o SSE) e o distribuidor."""
        for inscricao in list(self._inscricoes):
            inscricao.fila.put_nowait(FIM)
        if self._tarefa is not None:
            self._tarefa.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._tarefa
        self._tarefa = None
        self._loop = None

    # --- Conexões (só no loop do servidor) ----------------------------------------------

    def inscrever(self, usuario_id: int, papel: str, sessao_id: int) -> Inscricao:
        inscricao = Inscricao(usuario_id, papel, sessao_id)
        self._inscricoes.add(inscricao)
        return inscricao

    def inscrever_acompanhamento(self, atendimento_id: int) -> Inscricao:
        """Conexão da página pública: sem usuário nem sessão, presa a um atendimento."""
        inscricao = Inscricao(0, "acompanhamento", 0, atendimento_id=atendimento_id)
        self._inscricoes.add(inscricao)
        return inscricao

    def desinscrever(self, inscricao: Inscricao) -> None:
        self._inscricoes.discard(inscricao)

    @property
    def conexoes(self) -> int:
        return len(self._inscricoes)

    # --- Publicação (de qualquer thread, depois do commit) ------------------------------

    def _no_loop(self, funcao: Callable[..., None], *args: Any) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return  # sem servidor rodando (scripts, testes sem lifespan): nada a avisar
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            funcao(*args)
        else:
            loop.call_soon_threadsafe(funcao, *args)

    def publicar_fila(self, agora: datetime) -> None:
        """A fila mudou: recalcula o estado e manda a visão nova para todas as conexões."""
        self._no_loop(self._enfileirar_aviso, agora)

    def publicar_mensagem(self, usuario_id: int | None, dados: dict[str, Any]) -> None:
        if usuario_id is not None:  # balcão (D10): gravada, mas não aparece para ninguém
            self._no_loop(self._para_o_dono, usuario_id, ("mensagem", dados))

    def publicar_mensagem_retirada(self, usuario_id: int | None, dados: dict[str, Any]) -> None:
        if usuario_id is not None:
            self._no_loop(self._para_o_dono, usuario_id, ("mensagem_retirada", dados))

    def encerrar_usuario(self, usuario_id: int, exceto_sessao_id: int | None = None) -> None:
        """Fecha as conexões do usuário (desativado ou com as sessões apagadas)."""
        self._no_loop(
            self._encerrar, lambda i: i.usuario_id == usuario_id and i.sessao_id != exceto_sessao_id
        )

    def encerrar_sessao(self, sessao_id: int) -> None:
        """Fecha as conexões abertas com essa sessão (logout)."""
        self._no_loop(self._encerrar, lambda i: i.sessao_id == sessao_id)

    # --- No loop ------------------------------------------------------------------------

    def _enfileirar_aviso(self, agora: datetime) -> None:
        if self._avisos is not None:
            self._avisos.put_nowait(agora)

    def _para_o_dono(self, usuario_id: int, evento: Evento) -> None:
        for inscricao in self._inscricoes:
            if inscricao.papel == "cliente" and inscricao.usuario_id == usuario_id:
                inscricao.fila.put_nowait(evento)

    def _encerrar(self, criterio: Callable[[Inscricao], bool]) -> None:
        for inscricao in list(self._inscricoes):
            if inscricao.atendimento_id is None and criterio(inscricao):
                inscricao.fila.put_nowait(FIM)

    async def _distribuir_avisos(self) -> None:
        assert self._avisos is not None and self._calcular_visoes is not None
        while True:
            agora = await self._avisos.get()
            while not self._avisos.empty():  # junta os avisos acumulados: um cálculo só
                agora = max(agora, self._avisos.get_nowait())
            logadas = [i for i in self._inscricoes if i.atendimento_id is None]
            publicas = [i for i in self._inscricoes if i.atendimento_id is not None]
            try:
                if logadas:
                    visao = await anyio.to_thread.run_sync(self._calcular_visoes, agora)
                    for inscricao in logadas:
                        inscricao.fila.put_nowait(
                            ("fila", visao(inscricao.usuario_id, inscricao.papel))
                        )
                if publicas and self._calcular_acompanhamentos is not None:
                    ids = frozenset(i.atendimento_id for i in publicas if i.atendimento_id)
                    visoes = await anyio.to_thread.run_sync(
                        self._calcular_acompanhamentos, agora, ids
                    )
                    for inscricao in publicas:
                        dados = visoes.get(inscricao.atendimento_id or 0)
                        inscricao.fila.put_nowait(
                            ("acompanhamento", dados) if dados is not None else FIM
                        )
            except Exception:
                # Um erro de banco não derruba o hub: a próxima mudança tenta de novo.
                logger.exception("Falha ao recalcular a fila para o tempo real")
