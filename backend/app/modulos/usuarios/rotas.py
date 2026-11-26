"""Rotas de /usuarios: cadastro público, dados próprios e gestão da equipe pelo admin."""

from typing import Any, Literal

from fastapi import APIRouter, Response, status

from app.core.erros import ErroApp
from app.modulos.autenticacao import repositorio as sessoes
from app.modulos.autenticacao.dependencias import (
    AdminDep,
    ConexaoDep,
    UsuarioLogadoDep,
    agora_utc,
)
from app.modulos.autenticacao.esquemas import SessaoAberta
from app.modulos.autenticacao.rotas import abrir_sessao
from app.modulos.usuarios import repositorio
from app.modulos.usuarios.esquemas import (
    AtualizacaoPeloAdmin,
    AtualizacaoPropria,
    CadastroCliente,
    ListaUsuarios,
    NovoOperador,
    Usuario,
)

router = APIRouter(prefix="/usuarios", tags=["usuários"])

_NAO_ENCONTRADO = ErroApp(404, "nao_encontrado", "Usuário não encontrado")


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=SessaoAberta,
    summary="Criar conta de cliente (cadastro público)",
    responses={409: {"description": "E-mail já cadastrado"}},
)
def cadastrar_cliente(dados: CadastroCliente, response: Response, conexao: ConexaoDep) -> Any:
    """O papel é sempre `cliente`: um campo `papel` no corpo é ignorado. Já devolve logado."""
    with conexao:
        usuario_id = repositorio.criar_usuario(
            conexao,
            nome=dados.nome,
            email=dados.email,
            senha=dados.senha,
            papel="cliente",
            celular=dados.celular,
            whatsapp_consentimento=dados.whatsapp_consentimento,
            agora=agora_utc(),
        )
    return abrir_sessao(conexao, response, repositorio.buscar_por_id(conexao, usuario_id))


@router.get("/eu", response_model=Usuario, summary="Meus dados")
def meus_dados(usuario: UsuarioLogadoDep, conexao: ConexaoDep) -> Any:
    return repositorio.para_dict(repositorio.buscar_por_id(conexao, usuario.id))


@router.patch("/eu", response_model=Usuario, summary="Atualizar meus dados")
def atualizar_meus_dados(
    dados: AtualizacaoPropria, usuario: UsuarioLogadoDep, conexao: ConexaoDep
) -> Any:
    """Nome, celular e consentimento do WhatsApp. Só os campos enviados mudam."""
    campos = dados.model_dump(exclude_unset=True, exclude_none=True)
    with conexao:
        repositorio.atualizar_proprio(conexao, usuario.id, campos, agora_utc())
    return repositorio.para_dict(repositorio.buscar_por_id(conexao, usuario.id))


@router.get("", response_model=ListaUsuarios, summary="Listar usuários (admin)")
def listar_usuarios(
    _: AdminDep,
    conexao: ConexaoDep,
    papel: Literal["cliente", "operador", "admin"] | None = None,
    ativo: bool | None = None,
) -> Any:
    linhas = repositorio.listar(conexao, papel, ativo)
    return {"itens": [repositorio.para_dict(linha) for linha in linhas]}


@router.post(
    "/equipe",
    status_code=status.HTTP_201_CREATED,
    response_model=Usuario,
    summary="Criar operador (admin)",
    responses={409: {"description": "E-mail já cadastrado"}},
)
def criar_operador(dados: NovoOperador, admin: AdminDep, conexao: ConexaoDep) -> Any:
    """Cria um operador com a senha provisória informada pelo admin."""
    with conexao:
        usuario_id = repositorio.criar_usuario(
            conexao,
            nome=dados.nome,
            email=dados.email,
            senha=dados.senha,
            papel="operador",
            celular=dados.celular,
            criado_por_id=admin.id,
            agora=agora_utc(),
        )
    return repositorio.para_dict(repositorio.buscar_por_id(conexao, usuario_id))


@router.patch(
    "/{usuario_id}",
    response_model=Usuario,
    summary="Ativar ou desativar usuário (admin)",
    responses={404: {"description": "Usuário não existe"}, 409: {"description": "Não permitido"}},
)
def ativar_ou_desativar(
    usuario_id: int, dados: AtualizacaoPeloAdmin, admin: AdminDep, conexao: ConexaoDep
) -> Any:
    """Desativar apaga na hora todas as sessões do usuário."""
    alvo = repositorio.buscar_por_id(conexao, usuario_id)
    if alvo is None:
        raise _NAO_ENCONTRADO
    if not dados.ativo:
        if alvo["id"] == admin.id:
            raise ErroApp(409, "desativar_a_si_mesmo", "Você não pode desativar a sua conta")
        if (
            alvo["papel"] == "admin"
            and alvo["ativo"]
            and repositorio.contar_admins_ativos(conexao) <= 1
        ):
            raise ErroApp(409, "ultimo_admin", "Não é possível desativar o último admin")
    with conexao:
        repositorio.definir_ativo(conexao, usuario_id, dados.ativo, agora_utc())
        if not dados.ativo:
            sessoes.apagar_sessoes_do_usuario(conexao, usuario_id)
    return repositorio.para_dict(repositorio.buscar_por_id(conexao, usuario_id))
