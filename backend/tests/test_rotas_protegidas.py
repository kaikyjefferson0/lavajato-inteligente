"""Toda rota de /api/v1 exige sessão, a não ser as declaradas em ROTAS_PUBLICAS.

Percorre as rotas e procura as dependências de sessão na árvore de cada uma:
- `sessao_valida` (sessão, 401): toda rota não pública precisa dela, direto ou via outra;
- `usuario_logado` (sessão + senha provisória já trocada, 403): toda rota autenticada precisa
  dela, menos as de ROTAS_LIVRES_DA_TROCA, que justamente servem para trocar a senha.
Uma rota nova esquecida sem proteção quebra este teste.

O FastAPI 0.165 guarda os routers incluídos como `_IncludedRouter`; `iter_route_contexts`
(público) devolve cada rota com o caminho e as dependências efetivas, já com os prefixos.
"""

from collections.abc import Callable
from typing import Any

from fastapi.dependencies.models import Dependant
from fastapi.routing import iter_route_contexts

from app.main import PREFIXO_API, criar_app
from app.modulos.autenticacao.dependencias import (
    ROTAS_LIVRES_DA_TROCA,
    ROTAS_PUBLICAS,
    sessao_valida,
    usuario_logado,
)


def _depende_de(dependente: Dependant, funcao: Callable[..., Any]) -> bool:
    return any(sub.call is funcao or _depende_de(sub, funcao) for sub in dependente.dependencies)


def _rotas_da_api(app: Any = None) -> list[tuple[str, str, Any]]:
    rotas = []
    for rota in iter_route_contexts((app or criar_app()).routes):
        caminho, metodos = rota.path, rota.methods
        # Só rotas do FastAPI (com dependências). O /api/v1/openapi.json é uma Route do
        # Starlette criada pelo próprio FastAPI, pública por natureza.
        if getattr(rota, "dependant", None) is None:
            continue
        if caminho and metodos and caminho.startswith(PREFIXO_API):
            rotas.extend((metodo, caminho, rota) for metodo in sorted(metodos))
    return rotas


def test_toda_rota_nao_publica_exige_sessao() -> None:
    desprotegidas = [
        f"{metodo} {caminho}"
        for metodo, caminho, rota in _rotas_da_api()
        if (metodo, caminho) not in ROTAS_PUBLICAS
        and not _depende_de(rota.dependant, sessao_valida)
    ]

    assert desprotegidas == []


def test_toda_rota_autenticada_bloqueia_a_troca_de_senha_pendente() -> None:
    sem_bloqueio = [
        f"{metodo} {caminho}"
        for metodo, caminho, rota in _rotas_da_api()
        if (metodo, caminho) not in ROTAS_PUBLICAS | ROTAS_LIVRES_DA_TROCA
        and not _depende_de(rota.dependant, usuario_logado)
    ]

    assert sem_bloqueio == []


def test_rotas_livres_da_troca_existem_e_pedem_so_a_sessao() -> None:
    encontradas = {(metodo, caminho): rota for metodo, caminho, rota in _rotas_da_api()}

    assert encontradas.keys() >= ROTAS_LIVRES_DA_TROCA
    for chave in ROTAS_LIVRES_DA_TROCA:
        assert _depende_de(encontradas[chave].dependant, sessao_valida), chave
        assert not _depende_de(encontradas[chave].dependant, usuario_logado), chave


def test_rotas_publicas_existem_e_nao_pedem_sessao() -> None:
    encontradas = {(metodo, caminho): rota for metodo, caminho, rota in _rotas_da_api()}

    assert encontradas.keys() >= ROTAS_PUBLICAS
    assert ("GET", "/api/v1/sessoes/atual") in ROTAS_PUBLICAS
    for chave in ROTAS_PUBLICAS:
        assert not _depende_de(encontradas[chave].dependant, sessao_valida), chave


def test_encontra_as_rotas_dos_routers_incluidos() -> None:
    caminhos = {caminho for _, caminho, _ in _rotas_da_api()}

    assert {
        "/api/v1/usuarios/eu",
        "/api/v1/usuarios/eu/senha",
        "/api/v1/usuarios/equipe",
        "/api/v1/sessoes/atual",
    } <= caminhos


def test_o_teste_pega_uma_rota_esquecida() -> None:
    app = criar_app()

    @app.get(f"{PREFIXO_API}/esquecida")
    def esquecida() -> None: ...

    [rota] = [r for m, c, r in _rotas_da_api(app) if c.endswith("/esquecida")]
    assert not _depende_de(rota.dependant, sessao_valida)
