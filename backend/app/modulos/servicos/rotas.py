"""GET /servicos (cartões do agendamento e do balcão) e PATCH /servicos/{id} (tempo, só admin)."""

from typing import Annotated, Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.core.banco import transacao_imediata
from app.core.erros import ErroApp
from app.core.relogio import AgoraDep
from app.modulos.autenticacao.dependencias import AdminDep, ConexaoDep, UsuarioLogadoDep
from app.modulos.configuracoes.previsao import desligar_se_incompleta
from app.modulos.servicos import repositorio
from app.modulos.tempo_real.dependencias import HubDep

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


class MudancaDeServico(BaseModel):
    """Nesta versão só o tempo; preço e ativo ficam para o painel do admin."""

    model_config = ConfigDict(extra="forbid")

    duracao_min: Annotated[int, Field(ge=5, le=240)]


@router.patch(
    "/{servico_id}",
    response_model=Servico,
    summary="Muda o tempo de um tipo de lavagem (admin)",
    responses={404: {"description": "nao_encontrado"}},
)
def mudar(
    servico_id: int,
    dados: MudancaDeServico,
    admin: AdminDep,
    conexao: ConexaoDep,
    agora: AgoraDep,
    hub: HubDep,
) -> Any:
    """`duracao_min` de 5 a 240, com uma linha em `servicos_historico` se mudou. Depois confere o
    interruptor do tempo previsto (seção 8). A tela do admin salva pelo PATCH /configuracoes."""
    with transacao_imediata(conexao):
        if not repositorio.mudar_duracao(
            conexao, servico_id, dados.duracao_min, agora=agora, usuario_id=admin.id
        ):
            raise ErroApp(404, "nao_encontrado", "Tipo de lavagem não encontrado")
        desligar_se_incompleta(conexao, agora)
    hub.publicar_fila(agora)  # o tempo do tipo muda a previsão de quem está na fila
    return repositorio.para_dict(repositorio.buscar(conexao, servico_id))
