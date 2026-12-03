"""Rotas de /usuarios: cadastro público, dados próprios e gestão da equipe pelo admin."""

from typing import Any, Literal

from fastapi import APIRouter, Request, Response, status
from fastapi.exceptions import RequestValidationError

from app.core.banco import transacao
from app.core.erros import ErroApp
from app.core.seguranca import verificar_senha
from app.modulos.autenticacao import repositorio as sessoes
from app.modulos.autenticacao.dependencias import (
    AdminDep,
    ConexaoDep,
    SessaoValidaDep,
    UsuarioLogadoDep,
    agora_utc,
)
from app.modulos.autenticacao.esquemas import SessaoAberta
from app.modulos.autenticacao.rotas import (
    abrir_sessao,
    chave_limite,
    limite_login,
    recusar_se_bloqueado,
)
from app.modulos.demo.contas import EMAILS_PUBLICOS
from app.modulos.demo.rotas import recusar_na_demo
from app.modulos.tempo_real.dependencias import HubDep
from app.modulos.usuarios import repositorio
from app.modulos.usuarios.esquemas import (
    AtualizacaoPeloAdmin,
    AtualizacaoPropria,
    CadastroCliente,
    ListaUsuarios,
    NovoOperador,
    RedefinicaoPeloAdmin,
    TrocaDeSenha,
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
    with transacao(conexao):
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
def meus_dados(usuario: SessaoValidaDep, conexao: ConexaoDep) -> Any:
    """Liberada mesmo com a troca de senha pendente (o front lê `deve_trocar_senha` aqui)."""
    return repositorio.para_dict(repositorio.buscar_por_id(conexao, usuario.id))


@router.patch(
    "/eu/senha",
    response_model=Usuario,
    summary="Trocar a minha senha",
    responses={
        422: {"description": "Senha atual incorreta, senha nova fraca ou igual à atual"},
        429: {"description": "Muitas tentativas"},
    },
)
def trocar_minha_senha(
    dados: TrocaDeSenha,
    usuario: SessaoValidaDep,
    request: Request,
    conexao: ConexaoDep,
    hub: HubDep,
) -> Any:
    """Grava a senha nova, zera `deve_trocar_senha` e encerra as OUTRAS sessões.

    - Troca voluntária: `senha_atual` é obrigatória e conferida; errada conta como falha no
      limite da P4 (mesma chave e-mail + IP do login).
    - Troca obrigatória (senha provisória): `senha_atual` é opcional e não é conferida. A sessão
      já foi aberta com a provisória segundos antes; pedir de novo só atrapalha.
    Nos dois casos, a nova não pode ser igual à senha guardada (a atual ou a provisória).
    """
    if usuario.email in EMAILS_PUBLICOS:
        # As contas públicas da demonstração são de todos: a senha não muda até o reinício.
        recusar_na_demo("Trocar a senha das contas de demonstração")
    agora = agora_utc()
    hash_atual = repositorio.senha_hash(conexao, usuario.id)

    if not usuario.deve_trocar_senha:
        if not dados.senha_atual:
            raise RequestValidationError(
                [
                    {
                        "loc": ("body", "senha_atual"),
                        "msg": "Informe a senha atual",
                        "type": "value_error",
                    }
                ]
            )
        limite = limite_login(request)
        chave = chave_limite(usuario.email, request)
        recusar_se_bloqueado(limite, chave, agora)
        if not verificar_senha(dados.senha_atual, hash_atual):
            limite.registrar_falha(chave, agora)
            raise ErroApp(422, "senha_atual_incorreta", "A senha atual não confere")
        limite.limpar(chave)

    if verificar_senha(dados.senha_nova, hash_atual):
        raise ErroApp(422, "senha_nova_igual", "A senha nova precisa ser diferente da atual")

    with transacao(conexao):
        repositorio.gravar_nova_senha(conexao, usuario.id, dados.senha_nova, agora)
        sessoes.apagar_outras_sessoes(conexao, usuario.id, usuario.sessao_id)
    hub.encerrar_usuario(usuario.id, exceto_sessao_id=usuario.sessao_id)  # SSE das outras sessões
    return repositorio.para_dict(repositorio.buscar_por_id(conexao, usuario.id))


@router.patch("/eu", response_model=Usuario, summary="Atualizar meus dados")
def atualizar_meus_dados(
    dados: AtualizacaoPropria, usuario: UsuarioLogadoDep, conexao: ConexaoDep
) -> Any:
    """Nome, celular e consentimento do WhatsApp. Só os campos enviados mudam."""
    campos = dados.model_dump(exclude_unset=True, exclude_none=True)
    with transacao(conexao):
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
    """Cria um operador com a senha provisória informada pelo admin.

    Ele nasce com `deve_trocar_senha = 1`: só usa a API depois de criar a própria senha.
    """
    with transacao(conexao):
        usuario_id = repositorio.criar_usuario(
            conexao,
            nome=dados.nome,
            email=dados.email,
            senha=dados.senha,
            papel="operador",
            celular=dados.celular,
            criado_por_id=admin.id,
            deve_trocar_senha=True,
            agora=agora_utc(),
        )
    return repositorio.para_dict(repositorio.buscar_por_id(conexao, usuario_id))


@router.patch(
    "/{usuario_id}/senha",
    response_model=Usuario,
    summary="Redefinir a senha de um usuário (admin)",
    responses={
        404: {"description": "Usuário não existe"},
        422: {"description": "Senha fraca ou a própria conta (use PATCH /usuarios/eu/senha)"},
    },
)
def redefinir_senha(
    usuario_id: int,
    dados: RedefinicaoPeloAdmin,
    admin: AdminDep,
    conexao: ConexaoDep,
    hub: HubDep,
) -> Any:
    """O admin define uma senha provisória (operador ou cliente que esqueceu a senha).

    Grava o hash, marca `deve_trocar_senha = 1` e apaga TODAS as sessões do usuário: ele cai na
    hora e, no próximo login, só usa o app depois de criar a própria senha.
    """
    recusar_na_demo("Redefinir a senha de outra pessoa")
    if usuario_id == admin.id:
        raise ErroApp(
            422,
            "use_troca_propria",
            "Para a sua própria senha, use Trocar senha no menu da sua conta",
        )
    if repositorio.buscar_por_id(conexao, usuario_id) is None:
        raise _NAO_ENCONTRADO
    with transacao(conexao):
        repositorio.definir_senha_provisoria(
            conexao, usuario_id, dados.senha_provisoria, agora_utc()
        )
        sessoes.apagar_sessoes_do_usuario(conexao, usuario_id)
    hub.encerrar_usuario(usuario_id)  # o SSE aberto cai junto com as sessões
    return repositorio.para_dict(repositorio.buscar_por_id(conexao, usuario_id))


@router.patch(
    "/{usuario_id}",
    response_model=Usuario,
    summary="Ativar ou desativar usuário (admin)",
    responses={404: {"description": "Usuário não existe"}, 409: {"description": "Não permitido"}},
)
def ativar_ou_desativar(
    usuario_id: int,
    dados: AtualizacaoPeloAdmin,
    admin: AdminDep,
    conexao: ConexaoDep,
    hub: HubDep,
) -> Any:
    """Desativar apaga na hora todas as sessões do usuário (e fecha o SSE dele)."""
    if not dados.ativo:
        recusar_na_demo("Desativar contas")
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
            raise ErroApp(409, "ultimo_admin", "Não é possível desativar o último administrador")
    with transacao(conexao):
        repositorio.definir_ativo(conexao, usuario_id, dados.ativo, agora_utc())
        if not dados.ativo:
            sessoes.apagar_sessoes_do_usuario(conexao, usuario_id)
    if not dados.ativo:
        hub.encerrar_usuario(usuario_id)
    return repositorio.para_dict(repositorio.buscar_por_id(conexao, usuario_id))
