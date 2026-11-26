"""Rotas públicas de saúde, usadas pelo health check do Render e pela página inicial."""

import sqlite3

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.banco import abrir_conexao
from app.core.config import settings
from app.core.erros import resposta_erro
from app.core.migracoes import versao_atual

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
    summary="O banco responde e as migrações rodaram",
    responses={503: {"description": "Banco indisponível ou sem migrações"}},
)
def health_db() -> SaudeBanco | JSONResponse:
    try:
        conexao = abrir_conexao()
        try:
            versao = versao_atual(conexao)
        finally:
            conexao.close()
    except sqlite3.Error:
        return resposta_erro(503, "banco_indisponivel", "O banco de dados não está disponível")
    return SaudeBanco(
        status="ok",
        banco="ok",
        modo="turso" if settings.usa_turso else "sqlite",
        versao_schema=versao,
    )
