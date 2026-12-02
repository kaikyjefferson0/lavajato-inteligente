"""POST /sessoes (login), GET /sessoes/atual (há sessão?) e DELETE /sessoes/atual (logout)."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request, Response, status

from app.core.banco import Conexao, transacao
from app.core.erros import ErroApp
from app.core.seguranca import HASH_FALSO, verificar_senha
from app.modulos.autenticacao import repositorio
from app.modulos.autenticacao.dependencias import (
    DESTINO_POR_PAPEL,
    ConexaoDep,
    SessaoValidaDep,
    agora_utc,
    apagar_cookie,
    duracao_sessao,
    gravar_cookie,
    resolver_sessao,
)
from app.modulos.autenticacao.esquemas import Login, SessaoAberta, UsuarioResumo
from app.modulos.autenticacao.limite import LimiteTentativas
from app.modulos.usuarios import repositorio as repositorio_usuarios
from app.modulos.usuarios.esquemas import EstadoSessao

router = APIRouter(prefix="/sessoes", tags=["sessões"])


def abrir_sessao(conexao: Conexao, response: Response, usuario: Any) -> SessaoAberta:
    """Cria a sessão, grava o cookie e monta a resposta. Faz o commit."""
    agora = agora_utc()
    with transacao(conexao):
        repositorio.limpar_sessoes_expiradas(conexao, agora)
        token = repositorio.criar_sessao(conexao, usuario["id"], agora, duracao_sessao())
    gravar_cookie(response, token)
    return SessaoAberta(
        usuario=UsuarioResumo(
            id=usuario["id"],
            nome=usuario["nome"],
            papel=usuario["papel"],
            deve_trocar_senha=bool(usuario["deve_trocar_senha"]),
        ),
        destino=DESTINO_POR_PAPEL[usuario["papel"]],
    )


def limite_login(request: Request) -> LimiteTentativas:
    return request.app.state.limite_login


def chave_limite(email: str, request: Request) -> str:
    """Chave do limite da P4: e-mail + IP."""
    ip = request.client.host if request.client else "desconhecido"
    return f"{email}|{ip}"


def recusar_se_bloqueado(limite: LimiteTentativas, chave: str, agora: datetime) -> None:
    espera = limite.segundos_de_espera(chave, agora)
    if espera:
        raise ErroApp(
            429,
            "muitas_tentativas",
            "Muitas tentativas. Espere alguns minutos e tente de novo",
            headers={"Retry-After": str(espera)},
        )


@router.get(
    "/atual", response_model=EstadoSessao, summary="Há alguém logado? (público, sempre 200)"
)
def sessao_atual(request: Request, response: Response, conexao: ConexaoDep) -> Any:
    """Para o front saber se há sessão sem gerar 401 no console das telas públicas."""
    usuario = resolver_sessao(request, response, conexao)
    if usuario is None:
        return EstadoSessao(autenticado=False)
    linha = repositorio_usuarios.buscar_por_id(conexao, usuario.id)
    return EstadoSessao(autenticado=True, usuario=repositorio_usuarios.para_dict(linha))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=SessaoAberta,
    summary="Entrar (login)",
    responses={
        401: {"description": "E-mail ou senha incorretos"},
        429: {"description": "Muitas tentativas"},
    },
)
def entrar(dados: Login, request: Request, response: Response, conexao: ConexaoDep) -> Any:
    chave = chave_limite(dados.email, request)
    limite = limite_login(request)
    agora = agora_utc()
    recusar_se_bloqueado(limite, chave, agora)

    usuario = conexao.execute(
        "SELECT id, nome, papel, ativo, senha_hash, deve_trocar_senha FROM usuarios "
        "WHERE email = %s",
        (dados.email,),
    ).fetchone()
    # Sem conta, o scrypt roda do mesmo jeito: o tempo de resposta não revela se o e-mail existe.
    senha_confere = verificar_senha(dados.senha, usuario["senha_hash"] if usuario else HASH_FALSO)
    if usuario is None or not senha_confere or not usuario["ativo"]:
        limite.registrar_falha(chave, agora)
        raise ErroApp(401, "credenciais_invalidas", "E-mail ou senha incorretos")

    limite.limpar(chave)
    return abrir_sessao(conexao, response, usuario)


@router.delete(
    "/atual",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Sair (logout)",
    response_class=Response,
)
def sair(usuario: SessaoValidaDep, conexao: ConexaoDep, request: Request) -> Response:
    with transacao(conexao):
        repositorio.apagar_sessao(conexao, usuario.sessao_id)
    request.app.state.hub.encerrar_sessao(usuario.sessao_id)  # fecha o SSE desta sessão
    resposta = Response(status_code=status.HTTP_204_NO_CONTENT)
    apagar_cookie(resposta)
    return resposta
