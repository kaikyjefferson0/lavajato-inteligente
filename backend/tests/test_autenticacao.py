"""Login, logout, sessão (cookie e validade), limite de tentativas e CSRF."""

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.seguranca import hash_token
from app.main import criar_app
from tests.conftest import SENHA_PADRAO, entrar

LOGIN = "/api/v1/sessoes"
EU = "/api/v1/usuarios/eu"


def _sessoes(banco: Path) -> list[sqlite3.Row]:
    con = sqlite3.connect(banco)
    con.row_factory = sqlite3.Row
    try:
        return con.execute("SELECT * FROM sessoes").fetchall()
    finally:
        con.close()


def _executar(banco: Path, sql: str, parametros: tuple[object, ...] = ()) -> None:
    con = sqlite3.connect(banco)
    try:
        with con:
            con.execute(sql, parametros)
    finally:
        con.close()


@pytest.mark.parametrize(
    ("papel", "destino"),
    [("cliente", "/cliente"), ("operador", "/operador"), ("admin", "/admin")],
)
def test_login_devolve_o_usuario_e_o_destino_do_papel(
    cliente: TestClient, novo_usuario: Callable[..., int], papel: str, destino: str
) -> None:
    usuario_id = novo_usuario(papel, nome="Ana Lima")

    corpo = entrar(cliente, f"{papel}@exemplo.com")

    assert corpo == {
        "usuario": {
            "id": usuario_id,
            "nome": "Ana Lima",
            "papel": papel,
            "deve_trocar_senha": False,
        },
        "destino": destino,
    }
    assert cliente.get(EU).json()["papel"] == papel


def test_cookie_de_sessao_tem_as_flags_certas(
    cliente: TestClient, novo_usuario: Callable[..., int], banco_temporario: Path
) -> None:
    novo_usuario()

    resposta = cliente.post(LOGIN, json={"email": "cliente@exemplo.com", "senha": SENHA_PADRAO})

    cookie = resposta.headers["set-cookie"]
    partes = [parte.strip().lower() for parte in cookie.split(";")]
    assert partes[0].startswith("sessao=")
    assert "httponly" in partes
    assert "samesite=lax" in partes
    assert "path=/" in partes
    assert f"max-age={settings.SESSAO_HORAS * 3600}" in partes
    assert "secure" not in partes  # AMBIENTE=teste e COOKIE_SEGURO vazio
    # O banco guarda só o hash do token, nunca o token.
    token = cookie.split(";")[0].split("=", 1)[1]
    [sessao] = _sessoes(banco_temporario)
    assert sessao["token_hash"] == hash_token(token) != token
    assert len(token) >= 40


def test_cookie_secure_quando_cookie_seguro_ligado(
    cliente: TestClient, novo_usuario: Callable[..., int], monkeypatch: pytest.MonkeyPatch
) -> None:
    novo_usuario()
    monkeypatch.setattr(settings, "COOKIE_SEGURO", True)

    resposta = cliente.post(LOGIN, json={"email": "cliente@exemplo.com", "senha": SENHA_PADRAO})

    assert "secure" in [p.strip().lower() for p in resposta.headers["set-cookie"].split(";")]


def test_email_do_login_nao_diferencia_maiusculas(
    cliente: TestClient, novo_usuario: Callable[..., int]
) -> None:
    novo_usuario(email="bia@exemplo.com")

    assert entrar(cliente, "  BIA@Exemplo.com ")["destino"] == "/cliente"


@pytest.mark.parametrize(
    ("email", "senha"),
    [("cliente@exemplo.com", "senhaerrada1"), ("ninguem@exemplo.com", SENHA_PADRAO)],
)
def test_senha_errada_e_email_inexistente_tem_a_mesma_resposta(
    cliente: TestClient, novo_usuario: Callable[..., int], email: str, senha: str
) -> None:
    novo_usuario()

    resposta = cliente.post(LOGIN, json={"email": email, "senha": senha})

    assert resposta.status_code == 401
    assert resposta.json() == {
        "erro": {"codigo": "credenciais_invalidas", "mensagem": "E-mail ou senha incorretos"}
    }
    assert "set-cookie" not in resposta.headers


def test_429_depois_de_5_falhas_mesmo_com_a_senha_certa(
    cliente: TestClient, novo_usuario: Callable[..., int]
) -> None:
    novo_usuario()
    errado = {"email": "cliente@exemplo.com", "senha": "senhaerrada1"}

    assert [cliente.post(LOGIN, json=errado).status_code for _ in range(5)] == [401] * 5
    resposta = cliente.post(LOGIN, json={"email": "cliente@exemplo.com", "senha": SENHA_PADRAO})

    assert resposta.status_code == 429
    assert resposta.json()["erro"]["codigo"] == "muitas_tentativas"
    assert 0 < int(resposta.headers["retry-after"]) <= 15 * 60


def test_limite_e_por_email(cliente: TestClient, novo_usuario: Callable[..., int]) -> None:
    novo_usuario()
    novo_usuario(email="outra@exemplo.com")
    for _ in range(5):
        cliente.post(LOGIN, json={"email": "cliente@exemplo.com", "senha": "senhaerrada1"})

    assert entrar(cliente, "outra@exemplo.com")["destino"] == "/cliente"


def test_acerto_zera_a_contagem_de_falhas(
    cliente: TestClient, novo_usuario: Callable[..., int]
) -> None:
    novo_usuario()
    errado = {"email": "cliente@exemplo.com", "senha": "senhaerrada1"}
    for _ in range(4):
        cliente.post(LOGIN, json=errado)
    entrar(cliente, "cliente@exemplo.com")

    assert [cliente.post(LOGIN, json=errado).status_code for _ in range(5)] == [401] * 5


def test_logout_apaga_a_sessao_e_o_cookie(
    cliente: TestClient, novo_usuario: Callable[..., int], banco_temporario: Path
) -> None:
    novo_usuario()
    entrar(cliente, "cliente@exemplo.com")

    resposta = cliente.delete("/api/v1/sessoes/atual")

    assert resposta.status_code == 204
    assert 'sessao=""' in resposta.headers["set-cookie"] or "max-age=0" in (
        resposta.headers["set-cookie"].lower()
    )
    assert _sessoes(banco_temporario) == []
    assert cliente.get(EU).status_code == 401


def test_cookie_antigo_nao_vale_depois_do_logout(
    cliente: TestClient, novo_usuario: Callable[..., int]
) -> None:
    novo_usuario()
    entrar(cliente, "cliente@exemplo.com")
    token = cliente.cookies["sessao"]
    cliente.delete("/api/v1/sessoes/atual")

    cliente.cookies.set("sessao", token)

    assert cliente.get(EU).status_code == 401


def test_sem_sessao_da_401(cliente: TestClient) -> None:
    resposta = cliente.get(EU)

    assert resposta.status_code == 401
    assert resposta.json()["erro"]["codigo"] == "nao_autenticado"


def test_token_inventado_da_401(cliente: TestClient) -> None:
    cliente.cookies.set("sessao", "token-que-nao-existe")

    assert cliente.get(EU).status_code == 401


def test_sessao_expirada_nao_vale_e_e_apagada(
    cliente: TestClient, novo_usuario: Callable[..., int], banco_temporario: Path
) -> None:
    novo_usuario()
    entrar(cliente, "cliente@exemplo.com")
    passado = (datetime.now(UTC) - timedelta(minutes=1)).isoformat(timespec="seconds")
    _executar(banco_temporario, "UPDATE sessoes SET expira_em = ?", (passado,))

    resposta = cliente.get(EU)

    assert resposta.status_code == 401
    assert resposta.json()["erro"]["codigo"] == "nao_autenticado"
    assert _sessoes(banco_temporario) == []


def test_login_limpa_as_sessoes_expiradas(
    cliente: TestClient, novo_usuario: Callable[..., int], banco_temporario: Path
) -> None:
    novo_usuario()
    entrar(cliente, "cliente@exemplo.com")
    passado = (datetime.now(UTC) - timedelta(hours=1)).isoformat(timespec="seconds")
    _executar(banco_temporario, "UPDATE sessoes SET expira_em = ?", (passado,))

    with TestClient(criar_app()) as outro:
        entrar(outro, "cliente@exemplo.com")

    assert len(_sessoes(banco_temporario)) == 1


def test_sessao_passada_da_metade_e_renovada(
    cliente: TestClient, novo_usuario: Callable[..., int], banco_temporario: Path
) -> None:
    novo_usuario()
    entrar(cliente, "cliente@exemplo.com")
    perto_do_fim = datetime.now(UTC) + timedelta(hours=1)
    _executar(
        banco_temporario,
        "UPDATE sessoes SET expira_em = ?",
        (perto_do_fim.isoformat(timespec="seconds"),),
    )

    resposta = cliente.get(EU)

    assert resposta.status_code == 200
    assert "sessao=" in resposta.headers["set-cookie"]
    [sessao] = _sessoes(banco_temporario)
    assert datetime.fromisoformat(sessao["expira_em"]) > perto_do_fim + timedelta(hours=5)


def test_sessao_nova_nao_reenvia_cookie_a_cada_requisicao(
    cliente: TestClient, novo_usuario: Callable[..., int]
) -> None:
    novo_usuario()
    entrar(cliente, "cliente@exemplo.com")

    assert "set-cookie" not in cliente.get(EU).headers


# --- CSRF: escrita só com JSON ------------------------------------------------------------


@pytest.mark.parametrize(
    "tipo", ["application/x-www-form-urlencoded", "text/plain", "multipart/form-data"]
)
def test_escrita_sem_json_e_recusada(
    cliente: TestClient, novo_usuario: Callable[..., int], tipo: str
) -> None:
    novo_usuario()

    resposta = cliente.post(
        LOGIN,
        content=b'{"email": "cliente@exemplo.com", "senha": "senha123"}',
        headers={"Content-Type": tipo},
    )

    assert resposta.status_code == 415
    assert resposta.json()["erro"]["codigo"] == "tipo_nao_suportado"
    assert "set-cookie" not in resposta.headers


def test_json_com_charset_e_aceito(cliente: TestClient, novo_usuario: Callable[..., int]) -> None:
    novo_usuario()

    resposta = cliente.post(
        LOGIN,
        content=b'{"email": "cliente@exemplo.com", "senha": "senha123"}',
        headers={"Content-Type": "application/json; charset=utf-8"},
    )

    assert resposta.status_code == 201


def test_sem_cors(cliente: TestClient) -> None:
    resposta = cliente.options(
        LOGIN,
        headers={"Origin": "https://site-malicioso.com", "Access-Control-Request-Method": "POST"},
    )

    assert "access-control-allow-origin" not in resposta.headers
