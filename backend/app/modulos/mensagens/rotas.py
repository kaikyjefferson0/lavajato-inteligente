"""GET /mensagens: o chat do bot na tela do cliente (seção 13)."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.modulos.atendimentos import repositorio as atendimentos
from app.modulos.autenticacao.dependencias import ConexaoDep, UsuarioLogado, exigir_papel
from app.modulos.mensagens import servico
from app.modulos.mensagens.textos import TipoDoBot

router = APIRouter(prefix="/mensagens", tags=["mensagens"])

ClienteDep = Annotated[UsuarioLogado, Depends(exigir_papel("cliente"))]


class PixDaMensagem(BaseModel):
    chave: str  # normalizada: é o que o botão "Copiar chave PIX" copia
    tipo: str
    nome: str


class Mensagem(BaseModel):
    id: int
    atendimento_id: int
    tipo: TipoDoBot
    # Já montado; o front mostra com textContent e white-space: pre-line. Null na retirada.
    texto: str | None
    criado_em: str
    pix: PixDaMensagem | None  # a chave usada no envio (não muda se o admin trocar depois)
    com_pix: bool  # a mensagem levou PIX (vale também na retirada, que não traz a chave)
    retirada: bool  # o operador desfez a ação: a tela mostra "Esta mensagem foi cancelada"


class ListaMensagens(BaseModel):
    itens: list[Mensagem]


@router.get("", response_model=ListaMensagens, summary="O chat do meu atendimento ativo")
def listar(usuario: ClienteDep, conexao: ConexaoDep) -> Any:
    """As mensagens do bot do próprio atendimento ativo, da mais antiga para a mais nova. As
    retiradas (o operador desfez) vêm com `retirada: true`, sem o texto original nem o PIX.
    Sem pedido ativo, a lista vem vazia."""
    ativo = atendimentos.ativo_do_cliente(conexao, usuario.id)
    itens = servico.do_atendimento(conexao, ativo["id"]) if ativo is not None else []
    return {"itens": itens}
