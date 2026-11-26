"""Toda rota de /api/v1 exige sessão, a não ser as declaradas em ROTAS_PUBLICAS.

Percorre `app.routes` e procura `usuario_logado` na árvore de dependências de cada rota
(direto ou via `exigir_papel`). Uma rota nova esquecida sem proteção quebra este teste.

O FastAPI 0.165 guarda os routers incluídos como `_IncludedRouter`; `iter_route_contexts`
(público) devolve cada rota com o caminho e as dependências efetivas, já com os prefixos.
"""

from typing import Any

from fastapi.dependencies.models import Dependant
from fastapi.routing import iter_route_contexts

from app.main import PREFIXO_API, criar_app
from app.modulos.autenticacao.dependencias import ROTAS_PUBLICAS, usuario_logado


def _depende_de_login(dependente: Dependant) -> bool:
    return any(
        sub.call is usuario_logado or _depende_de_login(sub) for sub in dependente.dependencies
    )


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
        if (metodo, caminho) not in ROTAS_PUBLICAS and not _depende_de_login(rota.dependant)
    ]

    assert desprotegidas == []


def test_rotas_publicas_existem_e_nao_pedem_sessao() -> None:
    encontradas = {(metodo, caminho): rota for metodo, caminho, rota in _rotas_da_api()}

    assert encontradas.keys() >= ROTAS_PUBLICAS
    for chave in ROTAS_PUBLICAS:
        assert not _depende_de_login(encontradas[chave].dependant), chave


def test_encontra_as_rotas_dos_routers_incluidos() -> None:
    caminhos = {caminho for _, caminho, _ in _rotas_da_api()}

    assert {"/api/v1/usuarios/eu", "/api/v1/usuarios/equipe", "/api/v1/sessoes/atual"} <= caminhos


def test_o_teste_pega_uma_rota_esquecida() -> None:
    app = criar_app()

    @app.get(f"{PREFIXO_API}/esquecida")
    def esquecida() -> None: ...

    [rota] = [r for m, c, r in _rotas_da_api(app) if c.endswith("/esquecida")]
    assert not _depende_de_login(rota.dependant)
