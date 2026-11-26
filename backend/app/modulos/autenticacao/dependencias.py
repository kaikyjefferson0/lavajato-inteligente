"""Autenticação e autorização das rotas.

- `usuario_logado`: lê o cookie `sessao`, confere a sessão no banco e devolve quem é.
  Sem cookie, sessão inexistente, expirada ou usuário desativado → 401 `nao_autenticado`.
- `exigir_papel("admin")`, `exigir_papel("operador")`: papel errado → 403 `sem_permissao`.
  O admin passa em toda rota de operador (admin ⊇ operador). Rota só de cliente
  (`exigir_papel("cliente")`) não aceita o admin: ele não tem pedido próprio.
- `exigir_json`: escrita (POST/PUT/PATCH) só com Content-Type application/json (proteção
  contra CSRF junto com SameSite=Lax e a ausência de CORS).

Toda rota de /api/v1 depende de `usuario_logado` (direto ou via `exigir_papel`), a não ser as
de ROTAS_PUBLICAS. O teste tests/test_rotas_protegidas.py garante isso.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import Depends, Request, Response

from app.core.banco import Conexao, get_conexao
from app.core.config import settings
from app.core.erros import ErroApp
from app.modulos.autenticacao import repositorio

type Papel = Literal["cliente", "operador", "admin"]

NOME_COOKIE = "sessao"

ROTAS_PUBLICAS: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/api/v1/health"),
        ("GET", "/api/v1/health/db"),
        ("POST", "/api/v1/sessoes"),
        ("POST", "/api/v1/usuarios"),
    }
)

DESTINO_POR_PAPEL: dict[str, str] = {
    "cliente": "/cliente",
    "operador": "/operador",
    "admin": "/admin",
}

ConexaoDep = Annotated[Conexao, Depends(get_conexao)]


def agora_utc() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def duracao_sessao() -> timedelta:
    return timedelta(hours=settings.SESSAO_HORAS)


def gravar_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        NOME_COOKIE,
        token,
        max_age=int(duracao_sessao().total_seconds()),
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_seguro,
    )


def apagar_cookie(response: Response) -> None:
    response.delete_cookie(
        NOME_COOKIE, path="/", httponly=True, samesite="lax", secure=settings.cookie_seguro
    )


@dataclass(frozen=True)
class UsuarioLogado:
    id: int
    nome: str
    email: str
    papel: Papel
    sessao_id: int


_SEM_SESSAO = ErroApp(401, "nao_autenticado", "Entre na sua conta para continuar")


def usuario_logado(request: Request, response: Response, conexao: ConexaoDep) -> UsuarioLogado:
    token = request.cookies.get(NOME_COOKIE)
    if not token:
        raise _SEM_SESSAO
    linha = repositorio.buscar_sessao(conexao, token)
    if linha is None:
        raise _SEM_SESSAO

    agora = agora_utc()
    expira_em = datetime.fromisoformat(linha["expira_em"])
    if expira_em <= agora or not linha["ativo"]:
        with conexao:
            repositorio.apagar_sessao(conexao, linha["sessao_id"])
        raise ErroApp(401, "nao_autenticado", "Sua sessão terminou. Entre de novo")

    # Renovada no uso: passou da metade da validade, ganha a validade inteira de novo.
    duracao = duracao_sessao()
    if expira_em - agora < duracao / 2:
        with conexao:
            repositorio.renovar_sessao(conexao, linha["sessao_id"], agora, duracao)
        gravar_cookie(response, token)

    return UsuarioLogado(
        id=linha["id"],
        nome=linha["nome"],
        email=linha["email"],
        papel=linha["papel"],
        sessao_id=linha["sessao_id"],
    )


UsuarioLogadoDep = Annotated[UsuarioLogado, Depends(usuario_logado)]


def exigir_papel(*papeis: Papel) -> Callable[[UsuarioLogado], UsuarioLogado]:
    """Dependência que só deixa passar os papéis indicados (e o admin onde entra o operador)."""
    if not papeis:
        raise ValueError("Informe pelo menos um papel")
    permitidos: set[str] = set(papeis)
    if "operador" in permitidos:
        permitidos.add("admin")

    def _conferir(usuario: UsuarioLogadoDep) -> UsuarioLogado:
        if usuario.papel not in permitidos:
            raise ErroApp(403, "sem_permissao", "Você não tem permissão para isso")
        return usuario

    _conferir.__name__ = f"exigir_papel_{'_'.join(sorted(permitidos))}"
    return _conferir


AdminDep = Annotated[UsuarioLogado, Depends(exigir_papel("admin"))]

_METODOS_DE_ESCRITA = frozenset({"POST", "PUT", "PATCH"})


def exigir_json(request: Request) -> None:
    """Escrita só com JSON: um formulário de outro site não consegue enviar esse tipo sem CORS."""
    if request.method not in _METODOS_DE_ESCRITA:
        return
    tipo = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if tipo != "application/json":
        raise ErroApp(415, "tipo_nao_suportado", "Envie os dados em JSON")
