"""Aplicação FastAPI: API REST em /api/v1, documentação em /docs e o front compilado."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.core import saude
from app.core.banco import abrir_conexao
from app.core.config import settings
from app.core.erros import registrar_tratadores_de_erro
from app.core.estaticos import registrar_front
from app.core.migracoes import executar_migracoes

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

PREFIXO_API = "/api/v1"


def preparar_banco() -> None:
    """Roda as migrações pendentes. Chamada uma vez, na subida."""
    conexao = abrir_conexao(criar=True)
    try:
        executar_migracoes(conexao)
    finally:
        conexao.close()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    preparar_banco()
    yield


def criar_api_v1() -> APIRouter:
    """Agrega os routers da versão 1. Cada módulo de app/modulos entra aqui no seu PR."""
    api = APIRouter(prefix=PREFIXO_API)
    api.include_router(saude.router)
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
    registrar_tratadores_de_erro(app)
    app.include_router(criar_api_v1())
    # Por último: a rota coringa do front não pode encobrir nenhuma rota da API.
    registrar_front(app, settings.pasta_frontend)
    return app


app = criar_app()
