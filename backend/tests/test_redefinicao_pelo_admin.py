"""PATCH /usuarios/{id}/senha: o admin redefine a senha de um operador ou cliente."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.main import criar_app
from tests.conftest import SENHA_PADRAO, entrar

EU = "/api/v1/usuarios/eu"


def _redefinir(http: TestClient, usuario_id: int, senha: str = "provisoria9") -> object:
    return http.patch(f"/api/v1/usuarios/{usuario_id}/senha", json={"senha_provisoria": senha})


@pytest.fixture
def admin(cliente: TestClient, novo_usuario: Callable[..., int]) -> TestClient:
    novo_usuario("admin", nome="Dono")
    entrar(cliente, "admin@exemplo.com")
    return cliente


@pytest.mark.parametrize("papel", ["operador", "cliente"])
def test_admin_redefine_a_senha_e_as_sessoes_caem_na_hora(
    admin: TestClient, novo_usuario: Callable[..., int], papel: str
) -> None:
    usuario_id = novo_usuario(papel)
    with TestClient(criar_app()) as celular, TestClient(criar_app()) as tablet:
        entrar(celular, f"{papel}@exemplo.com")
        entrar(tablet, f"{papel}@exemplo.com")

        resposta = _redefinir(admin, usuario_id)

        assert resposta.status_code == 200
        assert resposta.json()["deve_trocar_senha"] is True
        assert resposta.json()["papel"] == papel
        assert celular.get(EU).status_code == 401
        assert tablet.get(EU).status_code == 401


@pytest.mark.parametrize("papel", ["operador", "cliente"])
def test_proximo_login_obriga_a_trocar(
    admin: TestClient, novo_usuario: Callable[..., int], papel: str
) -> None:
    usuario_id = novo_usuario(papel)
    _redefinir(admin, usuario_id)

    with TestClient(criar_app()) as http:
        falha = http.post(
            "/api/v1/sessoes", json={"email": f"{papel}@exemplo.com", "senha": SENHA_PADRAO}
        )
        assert falha.status_code == 401  # a senha antiga não vale mais

        login = entrar(http, f"{papel}@exemplo.com", "provisoria9")
        assert login["usuario"]["deve_trocar_senha"] is True
        bloqueada = http.patch(EU, json={"nome": "Outro nome"})
        assert bloqueada.status_code == 403
        assert bloqueada.json()["erro"]["codigo"] == "troca_de_senha_obrigatoria"

        # Troca obrigatória: não precisa repetir a provisória.
        troca = http.patch("/api/v1/usuarios/eu/senha", json={"senha_nova": "minhasenha5"})
        assert troca.status_code == 200
        assert http.patch(EU, json={"nome": "Outro nome"}).status_code == 200


@pytest.mark.parametrize("papel", ["cliente", "operador"])
def test_cliente_e_operador_recebem_403(
    cliente: TestClient, novo_usuario: Callable[..., int], papel: str
) -> None:
    novo_usuario(papel)
    alvo = novo_usuario("operador" if papel == "cliente" else "cliente", email="alvo@exemplo.com")
    entrar(cliente, f"{papel}@exemplo.com")

    resposta = _redefinir(cliente, alvo)

    assert resposta.status_code == 403
    assert resposta.json()["erro"]["codigo"] == "sem_permissao"


def test_sem_sessao_da_401(cliente: TestClient, novo_usuario: Callable[..., int]) -> None:
    alvo = novo_usuario()

    assert _redefinir(cliente, alvo).status_code == 401


def test_admin_na_propria_conta_recebe_422(admin: TestClient) -> None:
    eu = admin.get(EU).json()

    resposta = _redefinir(admin, eu["id"])

    assert resposta.status_code == 422
    assert resposta.json()["erro"]["codigo"] == "use_troca_propria"
    assert admin.get(EU).json()["deve_trocar_senha"] is False  # nada mudou


def test_usuario_inexistente_da_404(admin: TestClient) -> None:
    resposta = _redefinir(admin, 9999)

    assert resposta.status_code == 404
    assert resposta.json()["erro"]["codigo"] == "nao_encontrado"


@pytest.mark.parametrize("senha", ["curta1", "semnumeros", "12345678"])
def test_senha_provisoria_fraca_da_422(
    admin: TestClient, novo_usuario: Callable[..., int], senha: str
) -> None:
    alvo = novo_usuario("operador")

    resposta = _redefinir(admin, alvo, senha)

    assert resposta.status_code == 422
    assert resposta.json()["erro"]["detalhes"][0]["campo"] == "body.senha_provisoria"
