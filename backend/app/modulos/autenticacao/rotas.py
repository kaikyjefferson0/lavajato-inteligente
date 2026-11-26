"""POST /sessoes (login) e DELETE /sessoes/atual (logout)."""

from typing import Any

from fastapi import APIRouter, Request, Response, status

from app.core.banco import Conexao
from app.core.erros import ErroApp
from app.core.seguranca import HASH_FALSO, verificar_senha
from app.modulos.autenticacao import repositorio
from app.modulos.autenticacao.dependencias import (
    DESTINO_POR_PAPEL,
    ConexaoDep,
    UsuarioLogadoDep,
    agora_utc,
    apagar_cookie,
    duracao_sessao,
    gravar_cookie,
)
from app.modulos.autenticacao.esquemas import Login, SessaoAberta, UsuarioResumo
from app.modulos.autenticacao.limite import LimiteTentativas

router = APIRouter(prefix="/sessoes", tags=["sessões"])


def abrir_sessao(conexao: Conexao, response: Response, usuario: Any) -> SessaoAberta:
    """Cria a sessão, grava o cookie e monta a resposta. Faz o commit."""
    agora = agora_utc()
    with conexao:
        repositorio.limpar_sessoes_expiradas(conexao, agora)
        token = repositorio.criar_sessao(conexao, usuario["id"], agora, duracao_sessao())
    gravar_cookie(response, token)
    return SessaoAberta(
        usuario=UsuarioResumo(id=usuario["id"], nome=usuario["nome"], papel=usuario["papel"]),
        destino=DESTINO_POR_PAPEL[usuario["papel"]],
    )


def _limite(request: Request) -> LimiteTentativas:
    return request.app.state.limite_login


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
    ip = request.client.host if request.client else "desconhecido"
    chave = f"{dados.email}|{ip}"
    limite = _limite(request)
    agora = agora_utc()

    espera = limite.segundos_de_espera(chave, agora)
    if espera:
        raise ErroApp(
            429,
            "muitas_tentativas",
            "Muitas tentativas. Espere alguns minutos e tente de novo",
            headers={"Retry-After": str(espera)},
        )

    usuario = conexao.execute(
        "SELECT id, nome, papel, ativo, senha_hash FROM usuarios WHERE email = ?", (dados.email,)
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
def sair(usuario: UsuarioLogadoDep, conexao: ConexaoDep) -> Response:
    with conexao:
        repositorio.apagar_sessao(conexao, usuario.sessao_id)
    resposta = Response(status_code=status.HTTP_204_NO_CONTENT)
    apagar_cookie(resposta)
    return resposta
