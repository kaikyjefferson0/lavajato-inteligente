"""Rotas públicas de saúde, usadas pelo health check do Render e pela página inicial."""

import logging
import sqlite3

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.banco import abrir_conexao
from app.core.config import settings
from app.core.erros import resposta_erro
from app.core.migracoes import tabelas_faltando, versao_atual

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["saúde"])


class Saude(BaseModel):
    status: str


class SaudeBanco(BaseModel):
    status: str
    banco: str
    modo: str
    versao_schema: int


@router.get("", response_model=Saude, summary="A API está no ar")
def health() -> Saude:
    return Saude(status="ok")


@router.get(
    "/db",
    response_model=SaudeBanco,
    summary="O banco responde, as migrações rodaram e as tabelas de negócio existem",
    responses={503: {"description": "Banco indisponível, sem migrações ou incompleto"}},
)
def health_db() -> SaudeBanco | JSONResponse:
    try:
        conexao = abrir_conexao()
        try:
            versao = versao_atual(conexao)
            faltando = tabelas_faltando(conexao)
        finally:
            conexao.close()
    except sqlite3.Error:
        return resposta_erro(503, "banco_indisponivel", "O banco de dados não está disponível")
    if faltando:
        logger.error("Banco sem as tabelas: %s", ", ".join(faltando))
        return resposta_erro(503, "banco_incompleto", "O banco de dados está incompleto")
    return SaudeBanco(
        status="ok",
        banco="ok",
        modo="turso" if settings.usa_turso else "sqlite",
        versao_schema=versao,
    )
