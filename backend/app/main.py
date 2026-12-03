"""Aplicação FastAPI: API REST em /api/v1, documentação em /docs e o front compilado."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI

from app.core import saude
from app.core.banco import abrir_conexao, abrir_pool, fechar_pool
from app.core.cabecalhos import CabecalhosDeSeguranca
from app.core.config import settings
from app.core.erros import registrar_tratadores_de_erro
from app.core.estaticos import registrar_front
from app.core.migracoes import executar_migracoes
from app.modulos.acompanhamento import rotas as rotas_acompanhamento
from app.modulos.acompanhamento.limite import LimiteDoAcompanhamento
from app.modulos.agenda import rotas as rotas_agenda
from app.modulos.atendimentos import rotas as rotas_atendimentos
from app.modulos.autenticacao import rotas as rotas_sessoes
from app.modulos.autenticacao.dependencias import agora_utc, exigir_json
from app.modulos.autenticacao.limite import LimiteTentativas
from app.modulos.configuracoes import rotas as rotas_configuracoes
from app.modulos.demo import rotas as rotas_demo
from app.modulos.fila import rotas as rotas_fila
from app.modulos.historico import rotas as rotas_historico
from app.modulos.mensagens import rotas as rotas_mensagens
from app.modulos.mensagens.textos import carregar_textos
from app.modulos.notificacoes import rotas as rotas_webhook_whatsapp
from app.modulos.notificacoes.envio import Despachante
from app.modulos.notificacoes.provedores import criar_provedor
from app.modulos.relatorios import rotas as rotas_relatorios
from app.modulos.servicos import rotas as rotas_servicos
from app.modulos.tempo_real import rotas as rotas_tempo_real
from app.modulos.tempo_real.estado import calcular_acompanhamentos, calcular_visoes
from app.modulos.tempo_real.hub import Hub
from app.modulos.usuarios import rotas as rotas_usuarios
from app.modulos.usuarios.admin_inicial import garantir_admin_inicial

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

PREFIXO_API = "/api/v1"
# A mesma do backend/pyproject.toml e do frontend/package.json (há um teste).
VERSAO = "1.0.1"


def preparar_banco() -> None:
    """Roda as migrações pendentes e cria o admin inicial. Chamada uma vez, na subida, com a
    primeira conexão do pool (abrir outra só para isso custaria uma conexão a mais no Neon)."""
    with abrir_conexao() as conexao:
        executar_migracoes(conexao)
        garantir_admin_inicial(conexao, settings, agora_utc())


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Pool de conexões (seção 4). Se a subida falhar daqui em diante, ele é fechado.
    pool = abrir_pool()
    try:
        preparar_banco()
        # Textos do bot validados na subida: arquivo errado (chave faltando ou a mais, variável
        # desconhecida) levanta ErroMensagensBot e a API não sobe.
        app.state.mensagens_bot = carregar_textos(settings.arquivo_mensagens_bot)
    except BaseException:
        fechar_pool(pool)
        raise
    # O loop do servidor fica guardado no hub: as rotas síncronas (threads) publicam nele.
    app.state.hub.iniciar(asyncio.get_running_loop())
    # WhatsApp: as `pendente` de menos de 1 h (o processo caiu no meio do envio) voltam à fila.
    reprocesso = asyncio.create_task(app.state.whatsapp.reprocessar_pendentes())
    try:
        yield
    finally:
        reprocesso.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await reprocesso
        await app.state.hub.parar()
        fechar_pool(pool)


def criar_api_v1() -> APIRouter:
    """Agrega os routers da versão 1. Cada módulo de app/modulos entra aqui no seu PR.

    `exigir_json` vale para todas: escrita só com Content-Type application/json (CSRF).
    Não há CORSMiddleware: o front é servido pela mesma origem, então nenhum outro site
    consegue ler as respostas nem mandar JSON com o cookie.
    """
    api = APIRouter(prefix=PREFIXO_API, dependencies=[Depends(exigir_json)])
    api.include_router(saude.router)
    api.include_router(rotas_sessoes.router)
    api.include_router(rotas_usuarios.router)
    api.include_router(rotas_servicos.router)
    api.include_router(rotas_configuracoes.router)
    api.include_router(rotas_agenda.router)
    api.include_router(rotas_atendimentos.router)
    api.include_router(rotas_fila.router)
    api.include_router(rotas_mensagens.router)
    api.include_router(rotas_tempo_real.router)
    api.include_router(rotas_acompanhamento.router)
    api.include_router(rotas_webhook_whatsapp.router)
    api.include_router(rotas_relatorios.router)
    api.include_router(rotas_historico.router)
    api.include_router(rotas_demo.router)
    return api


def criar_app() -> FastAPI:
    app = FastAPI(
        title="lavajato-inteligente",
        version=VERSAO,
        summary="Agendamento e fila de lava-jato",
        docs_url="/docs",
        redoc_url=None,
        openapi_url=f"{PREFIXO_API}/openapi.json",
        lifespan=lifespan,
    )
    # Limite de tentativas de login (P4), em memória e por instância da aplicação.
    app.state.limite_login = LimiteTentativas()
    # Hub do SSE (seção 11), em memória: exige 1 processo (o Dockerfile usa --workers 1).
    app.state.hub = Hub(calcular_visoes, calcular_acompanhamentos)
    # Página pública de acompanhamento: limite por IP contra varredura de tokens.
    app.state.limite_acompanhamento = LimiteDoAcompanhamento()
    # WhatsApp (seção 12): console por padrão; Cloud API com WHATSAPP_ATIVO=true.
    app.state.whatsapp = Despachante(criar_provedor(), app.state.hub)
    logging.getLogger(__name__).info(
        "WhatsApp em modo %s",
        "Cloud API" if settings.WHATSAPP_ATIVO else "console (WHATSAPP_ATIVO=false)",
    )
    registrar_tratadores_de_erro(app)
    # Cabeçalhos de segurança em toda resposta; HSTS só em produção (HTTPS).
    app.add_middleware(CabecalhosDeSeguranca, hsts=settings.AMBIENTE == "producao")
    app.include_router(criar_api_v1())
    # Por último: a rota coringa do front não pode encobrir nenhuma rota da API.
    registrar_front(app, settings.pasta_frontend)
    return app


app = criar_app()
