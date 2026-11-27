"""GET /servicos: os tipos de lavagem (cartões do agendamento e do balcão)."""

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.modulos.autenticacao.dependencias import ConexaoDep, UsuarioLogadoDep
from app.modulos.servicos import repositorio

router = APIRouter(prefix="/servicos", tags=["serviços"])


class Servico(BaseModel):
    id: int
    nome: str
    descricao: str
    preco_centavos: int
    duracao_min: int | None
    ativo: bool
    ordem: int


class ListaServicos(BaseModel):
    itens: list[Servico]


@router.get("", response_model=ListaServicos, summary="Tipos de lavagem")
def listar(usuario: UsuarioLogadoDep, conexao: ConexaoDep, incluir_inativos: bool = False) -> Any:
    """Todos veem os ativos; só o admin pede também os inativos (`?incluir_inativos=true`)."""
    todos = incluir_inativos and usuario.papel == "admin"
    linhas = repositorio.listar(conexao, incluir_inativos=todos)
    return {"itens": [repositorio.para_dict(linha) for linha in linhas]}
