"""Ajustes de produção: URL_SITE, cookie Secure e cabeçalhos de segurança."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings, settings
from tests.conftest import SENHA_PADRAO

NEON = "postgresql://u:s@ep-exemplo.us-east-1.aws.neon.tech/neondb?sslmode=require"
LOGIN = "/api/v1/sessoes"


def _config(**valores: object) -> Settings:
    return Settings(_env_file=None, **valores)  # type: ignore[call-arg]


def _producao(**valores: object) -> Settings:
    return _config(AMBIENTE="producao", DATABASE_URL=NEON, **valores)


# --- URL_SITE --------------------------------------------------------------------------


def test_fora_de_producao_o_padrao_e_o_vite_local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("URL_SITE", raising=False)
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    assert _config(AMBIENTE="desenvolvimento").URL_SITE == "http://localhost:5173"


def test_producao_aceita_https_publico_e_tira_a_barra_do_fim() -> None:
    config = _producao(URL_SITE="https://lavajato.onrender.com/")

    assert config.URL_SITE == "https://lavajato.onrender.com"
    assert config.url_acompanhamento("abc") == "https://lavajato.onrender.com/acompanhar/abc"


def test_url_site_vazia_usa_a_do_render(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("URL_SITE", raising=False)
    config = _producao(RENDER_EXTERNAL_URL="https://lavajato.onrender.com")

    assert config.URL_SITE == "https://lavajato.onrender.com"


def test_url_site_explicita_vence_a_do_render() -> None:
    config = _producao(
        URL_SITE="https://lavajato.exemplo.com", RENDER_EXTERNAL_URL="https://x.onrender.com"
    )
    assert config.URL_SITE == "https://lavajato.exemplo.com"


@pytest.mark.parametrize(
    ("url", "motivo"),
    [
        ("", "https://"),
        ("http://lavajato.onrender.com", "https://"),
        ("lavajato.onrender.com", "https://"),
        ("https://localhost:8000", "local"),
        ("https://127.0.0.1", "local"),
        ("https://[::1]:8000", "local"),
        ("https://app.localhost", "local"),
    ],
)
def test_producao_recusa_url_site_sem_https_ou_local(
    url: str, motivo: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    with pytest.raises(ValidationError, match=motivo):
        _producao(URL_SITE=url)


# --- Cookie Secure ---------------------------------------------------------------------


def _partes_do_cookie(cabecalho: str) -> list[str]:
    return [parte.strip().lower() for parte in cabecalho.split(";")]


def test_em_producao_o_cookie_de_sessao_e_secure_sem_configurar_nada(
    cliente: TestClient, novo_usuario: Callable[..., int], monkeypatch: pytest.MonkeyPatch
) -> None:
    novo_usuario()
    monkeypatch.setattr(settings, "AMBIENTE", "producao")
    monkeypatch.setattr(settings, "COOKIE_SEGURO", None)

    login = cliente.post(LOGIN, json={"email": "cliente@exemplo.com", "senha": SENHA_PADRAO})
    partes = _partes_do_cookie(login.headers["set-cookie"])

    assert {"secure", "httponly", "samesite=lax", "path=/"} <= set(partes)
    # O cookie é Secure; o TestClient não o devolve por http, então o logout leva o cabeçalho.
    token = login.headers["set-cookie"].split(";")[0].split("=", 1)[1]
    saida = cliente.delete(LOGIN + "/atual", headers={"Cookie": f"sessao={token}"})
    assert saida.status_code == 204
    assert "secure" in _partes_do_cookie(saida.headers["set-cookie"])


def test_configuracao_padrao_de_producao_liga_o_secure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COOKIE_SEGURO", raising=False)
    config = _producao(URL_SITE="https://lavajato.onrender.com")
    assert config.COOKIE_SEGURO is None
    assert config.cookie_seguro is True
