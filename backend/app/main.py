"""Aplicação FastAPI: API REST em /api/v1, documentação em /docs e o front compilado."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI

from app.core import saude
from app.core.banco import abrir_conexao
from app.core.config import settings
from app.core.erros import registrar_tratadores_de_erro
from app.core.estaticos import registrar_front
from app.core.migracoes import executar_migracoes
from app.modulos.agenda import rotas as rotas_agenda
from app.modulos.atendimentos import rotas as rotas_atendimentos
from app.modulos.autenticacao import rotas as rotas_sessoes
from app.modulos.autenticacao.dependencias import agora_utc, exigir_json
from app.modulos.autenticacao.limite import LimiteTentativas
from app.modulos.configuracoes import rotas as rotas_configuracoes
from app.modulos.fila import rotas as rotas_fila
from app.modulos.servicos import rotas as rotas_servicos
from app.modulos.usuarios import rotas as rotas_usuarios
from app.modulos.usuarios.admin_inicial import garantir_admin_inicial

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

PREFIXO_API = "/api/v1"


def preparar_banco() -> None:
    """Roda as migrações pendentes e cria o admin inicial. Chamada uma vez, na subida."""
    conexao = abrir_conexao(criar=True)
    try:
        executar_migracoes(conexao)
        garantir_admin_inicial(conexao, settings, agora_utc())
    finally:
        conexao.close()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    preparar_banco()
    yield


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
    return api


def criar_app() -> FastAPI:
    app = FastAPI(
        title="lavajato-inteligente",
        version="0.1.0",
        summary="Agendamento e fila de lava-jato",
        docs_url="/docs",
        redoc_url=None,
        openapi_url=f"{PREFIXO_API}/openapi.json",
        lifespan=lifespan,
    )
    # Limite de tentativas de login (P4), em memória e por instância da aplicação.
    app.state.limite_login = LimiteTentativas()
    registrar_tratadores_de_erro(app)
    app.include_router(criar_api_v1())
    # Por último: a rota coringa do front não pode encobrir nenhuma rota da API.
    registrar_front(app, settings.pasta_frontend)
    return app


app = criar_app()
