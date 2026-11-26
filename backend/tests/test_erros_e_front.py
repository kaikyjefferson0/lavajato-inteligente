"""Erro padrão da API e entrega do front compilado (fallback para index.html, nunca em /api)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.erros import ErroApp
from app.main import criar_app


def test_rota_inexistente_da_api_usa_o_erro_padrao(cliente: TestClient) -> None:
    resposta = cliente.get("/api/v1/nao-existe")

    assert resposta.status_code == 404
    assert resposta.json() == {
        "erro": {"codigo": "nao_encontrado", "mensagem": "Recurso não encontrado"}
    }


def test_metodo_errado_usa_o_erro_padrao(cliente: TestClient) -> None:
    resposta = cliente.post("/api/v1/health")

    assert resposta.status_code == 405
    assert resposta.json()["erro"]["codigo"] == "metodo_nao_permitido"


def test_erro_app_e_validacao_no_formato_padrao() -> None:
    app = criar_app()

    @app.get("/api/v1/_teste/conflito")
    def conflito() -> None:
        raise ErroApp(409, "horario_lotado", "Esse horário não tem mais vagas")

    @app.get("/api/v1/_teste/numero")
    def numero(n: int) -> int:
        return n

    with TestClient(app) as http:
        r409 = http.get("/api/v1/_teste/conflito")
        r422 = http.get("/api/v1/_teste/numero", params={"n": "abc"})

    assert r409.status_code == 409
    assert r409.json() == {
        "erro": {"codigo": "horario_lotado", "mensagem": "Esse horário não tem mais vagas"}
    }
    assert r422.status_code == 422
    corpo = r422.json()["erro"]
    assert corpo["codigo"] == "dados_invalidos"
    assert corpo["detalhes"][0]["campo"] == "query.n"


@pytest.fixture
def com_front(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id=root></div>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "segredo.txt").write_text("não deveria sair", encoding="utf-8")
    monkeypatch.setattr(settings, "FRONTEND_DIST", dist)
    with TestClient(criar_app()) as http:
        yield http


@pytest.mark.parametrize("rota", ["/", "/login", "/cliente", "/operador", "/admin/financas"])
def test_rotas_do_front_devolvem_o_index(com_front: TestClient, rota: str) -> None:
    resposta = com_front.get(rota)

    assert resposta.status_code == 200
    assert "<div id=root>" in resposta.text
    assert resposta.headers["cache-control"] == "no-cache"


def test_assets_saem_com_cache_longo(com_front: TestClient) -> None:
    resposta = com_front.get("/assets/app.js")

    assert resposta.status_code == 200
    assert "immutable" in resposta.headers["cache-control"]


@pytest.mark.parametrize("rota", ["/api", "/api/v1/nao-existe", "/api/v2/health"])
def test_api_nunca_cai_no_index(com_front: TestClient, rota: str) -> None:
    resposta = com_front.get(rota)

    assert resposta.status_code == 404
    assert resposta.json()["erro"]["codigo"] == "nao_encontrado"


def test_api_continua_respondendo_com_o_front_montado(com_front: TestClient) -> None:
    assert com_front.get("/api/v1/health").json() == {"status": "ok"}


def test_nao_sai_da_pasta_do_build(com_front: TestClient) -> None:
    resposta = com_front.get("/..%2Fsegredo.txt")

    assert "não deveria sair" not in resposta.text
