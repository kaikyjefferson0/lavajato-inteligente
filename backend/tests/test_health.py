from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout
from pydantic import SecretStr

from app.core import banco, saude
from app.core.config import settings
from app.core.migracoes import MIGRACOES, executar_migracoes
from tests.conftest import conectar_banco

SITE = "https://lavajato.onrender.com"


def _usar_banco(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    """O /health/db passa a abrir conexões avulsas nesta URL (sem o pool do app)."""
    monkeypatch.setattr(banco, "_pool", None)
    monkeypatch.setattr(settings, "DATABASE_URL", SecretStr(url))


def test_health_responde_ok(cliente: TestClient) -> None:
    resposta = cliente.get("/api/v1/health")

    assert resposta.status_code == 200
    assert resposta.json() == {"status": "ok"}


def test_health_db_responde_ok_depois_das_migracoes(cliente: TestClient) -> None:
    resposta = cliente.get("/api/v1/health/db")

    assert resposta.status_code == 200
    assert resposta.json() == {
        "status": "ok",
        "banco": "ok",
        "modo": "postgresql",
        "versao_schema": len(MIGRACOES),
    }


def test_health_db_da_503_se_faltar_tabela_de_negocio(
    cliente: TestClient, banco_vazio: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    with conectar_banco(banco_vazio, autocommit=True) as con:
        executar_migracoes(con)
        con.execute("DROP TABLE notificacoes")
    _usar_banco(monkeypatch, banco_vazio)

    resposta = cliente.get("/api/v1/health/db")

    assert resposta.status_code == 503
    assert resposta.json() == {
        "erro": {"codigo": "banco_incompleto", "mensagem": "O banco de dados está incompleto"}
    }


def test_health_db_da_503_com_o_banco_fora_do_ar(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Nenhum servidor escuta na porta 1: a conexão falha na hora.
    _usar_banco(monkeypatch, "postgresql://lavajato:lavajato@127.0.0.1:1/lavajato")
    monkeypatch.setattr(settings, "BANCO_TIMEOUT_CONEXAO", 2)

    resposta = cliente.get("/api/v1/health/db")

    assert resposta.status_code == 503
    assert resposta.json() == {
        "erro": {"codigo": "banco_indisponivel", "mensagem": "O banco de dados não está disponível"}
    }


def test_health_db_da_503_sem_as_migracoes(
    cliente: TestClient, banco_vazio: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _usar_banco(monkeypatch, banco_vazio)

    resposta = cliente.get("/api/v1/health/db")

    assert resposta.status_code == 503
    assert resposta.json()["erro"]["codigo"] == "banco_incompleto"


def test_health_db_da_503_com_o_pool_esgotado(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem conexão livre no tempo do pool (o Neon demorando a acordar): 503, não 500."""

    @contextmanager
    def pool_esgotado() -> Iterator[None]:
        raise PoolTimeout("nenhuma conexão livre")
        yield  # pragma: no cover

    monkeypatch.setattr(saude, "abrir_conexao", pool_esgotado)

    resposta = cliente.get("/api/v1/health/db")

    assert resposta.status_code == 503
    assert resposta.json()["erro"]["codigo"] == "banco_indisponivel"


def test_health_nao_toca_no_banco(cliente: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """O health check do Render usa /health: não acorda o Neon."""
    _usar_banco(monkeypatch, "postgresql://lavajato:lavajato@127.0.0.1:1/lavajato")
    monkeypatch.setattr(saude, "abrir_conexao", None)

    assert cliente.get("/api/v1/health").status_code == 200


def test_documentacao_em_docs(cliente: TestClient) -> None:
    assert cliente.get("/docs").status_code == 200
    esquema = cliente.get("/api/v1/openapi.json").json()
    assert "/api/v1/health" in esquema["paths"]
    assert "/api/v1/health/db" in esquema["paths"]


def test_env_example_copiado_para_env_sobe(monkeypatch: pytest.MonkeyPatch) -> None:
    """Variáveis vazias do .env.example (COOKIE_SEGURO=, FRONTEND_DIST=) usam o padrão."""
    from app.core.config import RAIZ_REPOSITORIO, Settings

    for nome in ("COOKIE_SEGURO", "FRONTEND_DIST", "AMBIENTE"):
        monkeypatch.delenv(nome, raising=False)

    config = Settings(_env_file=RAIZ_REPOSITORIO / ".env.example")  # type: ignore[call-arg]

    assert config.COOKIE_SEGURO is None
    assert config.FRONTEND_DIST is None
    assert config.cookie_seguro is (config.AMBIENTE == "producao")


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://u:s@ep-exemplo.us-east-1.aws.neon.tech/neondb",
        "postgresql://u:s@ep-exemplo.us-east-1.aws.neon.tech/neondb?sslmode=prefer",
        "postgresql://u:s@ep-exemplo.us-east-1.aws.neon.tech/neondb?sslmode=disable",
    ],
)
def test_producao_sem_ssl_obrigatorio_nao_sobe(url: str) -> None:
    from pydantic import ValidationError

    from app.core.config import Settings

    with pytest.raises(ValidationError, match="sslmode=require"):
        Settings(_env_file=None, AMBIENTE="producao", DATABASE_URL=url, URL_SITE=SITE)  # type: ignore[call-arg]


@pytest.mark.parametrize("modo", ["require", "verify-full"])
def test_producao_com_ssl_obrigatorio_sobe(modo: str) -> None:
    from app.core.config import Settings

    url = f"postgresql://u:s@ep-exemplo.us-east-1.aws.neon.tech/neondb?sslmode={modo}"
    config = Settings(_env_file=None, AMBIENTE="producao", DATABASE_URL=url, URL_SITE=SITE)  # type: ignore[call-arg]

    assert config.url_banco == url
    assert "s@ep" not in repr(config)  # a senha da URL não vai para o log


def test_versao_e_a_mesma_no_back_no_front_e_no_docs(cliente: TestClient) -> None:
    import json
    import tomllib

    from app.core.config import RAIZ_REPOSITORIO
    from app.main import VERSAO

    pyproject = tomllib.loads((RAIZ_REPOSITORIO / "backend" / "pyproject.toml").read_text("utf-8"))
    package = json.loads((RAIZ_REPOSITORIO / "frontend" / "package.json").read_text("utf-8"))

    assert pyproject["project"]["version"] == package["version"] == VERSAO
    assert cliente.get("/api/v1/openapi.json").json()["info"]["version"] == VERSAO
