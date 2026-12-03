"""Modo demonstração (DEMO=true): GET /demo, a configuração e o que fica bloqueado."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, settings
from tests.conftest import SENHA_PADRAO, entrar

SENHA_DEMO = "Vitrine2027demo"
U = "/api/v1/usuarios"


@pytest.fixture
def demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "DEMO", True)
    monkeypatch.setattr(settings, "SENHA_DEMO_PUBLICA", SecretStr(SENHA_DEMO))


@pytest.fixture
def admin_logado(cliente: TestClient, novo_usuario: Callable[..., int]) -> TestClient:
    novo_usuario("admin", email="admin@demo.invalid")
    entrar(cliente, "admin@demo.invalid")
    return cliente


# --- GET /demo -------------------------------------------------------------------------


def test_fora_da_demo_o_login_nao_mostra_acessos(cliente: TestClient) -> None:
    resposta = cliente.get("/api/v1/demo")

    assert resposta.status_code == 200
    assert resposta.json() == {"ativo": False, "contas": [], "senha": None}


@pytest.mark.usefixtures("demo")
def test_na_demo_mostra_as_tres_contas_publicas_e_a_senha(cliente: TestClient) -> None:
    corpo = cliente.get("/api/v1/demo").json()

    assert corpo == {
        "ativo": True,
        "contas": [
            {"papel": "admin", "email": "admin@demo.invalid"},
            {"papel": "operador", "email": "operador@demo.invalid"},
            {"papel": "cliente", "email": "cliente@demo.invalid"},
        ],
        "senha": SENHA_DEMO,
    }


# --- Configuração ----------------------------------------------------------------------


def _config(**valores: object) -> Settings:
    return Settings(_env_file=None, **valores)  # type: ignore[call-arg]


@pytest.mark.parametrize(
    ("senha", "motivo"),
    [(None, "exige SENHA_DEMO_PUBLICA"), ("", "exige"), ("curta1", "8 caracteres")],
)
def test_demo_sem_senha_valida_nao_sobe(
    senha: str | None, motivo: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SENHA_DEMO_PUBLICA", raising=False)
    with pytest.raises(ValidationError, match=motivo):
        _config(DEMO=True, SENHA_DEMO_PUBLICA=senha)


def test_demo_com_senha_valida_sobe_e_a_senha_nao_aparece_no_repr() -> None:
    config = _config(DEMO=True, SENHA_DEMO_PUBLICA=SENHA_DEMO)

    assert config.DEMO is True
    assert SENHA_DEMO not in repr(config)


# --- O que fica bloqueado na demonstração ----------------------------------------------


@pytest.mark.usefixtures("demo")
def test_redefinir_a_senha_de_outra_pessoa_e_bloqueado(
    admin_logado: TestClient, novo_usuario: Callable[..., int]
) -> None:
    operador = novo_usuario("operador", email="operador@demo.invalid")

    resposta = admin_logado.patch(f"{U}/{operador}/senha", json={"senha_provisoria": "outra1234"})

    assert resposta.status_code == 403
    assert resposta.json()["erro"]["codigo"] == "bloqueado_na_demo"
    entrar(admin_logado, "operador@demo.invalid")  # a senha continua a mesma


@pytest.mark.usefixtures("demo")
def test_desativar_e_bloqueado_mas_ativar_nao(
    admin_logado: TestClient, novo_usuario: Callable[..., int]
) -> None:
    alvo = novo_usuario("cliente", email="cliente@demo.invalid")

    resposta = admin_logado.patch(f"{U}/{alvo}", json={"ativo": False})
    assert resposta.status_code == 403
    assert resposta.json()["erro"]["codigo"] == "bloqueado_na_demo"

    assert admin_logado.patch(f"{U}/{alvo}", json={"ativo": True}).status_code == 200


@pytest.mark.usefixtures("demo")
@pytest.mark.parametrize("papel", ["admin", "operador", "cliente"])
def test_conta_publica_nao_troca_a_propria_senha(
    cliente: TestClient, novo_usuario: Callable[..., int], papel: str
) -> None:
    email = f"{papel}@demo.invalid"
    novo_usuario(papel, email=email)
    entrar(cliente, email)

    resposta = cliente.patch(
        f"{U}/eu/senha", json={"senha_atual": SENHA_PADRAO, "senha_nova": "minhanova123"}
    )

    assert resposta.status_code == 403
    assert resposta.json()["erro"]["codigo"] == "bloqueado_na_demo"
    entrar(cliente, email)  # a senha pública continua valendo


@pytest.mark.usefixtures("demo")
def test_quem_se_cadastrou_na_demo_troca_a_propria_senha(
    cliente: TestClient, novo_usuario: Callable[..., int]
) -> None:
    novo_usuario("cliente", email="recrutadora@exemplo.com")
    entrar(cliente, "recrutadora@exemplo.com")

    resposta = cliente.patch(
        f"{U}/eu/senha", json={"senha_atual": SENHA_PADRAO, "senha_nova": "minhanova123"}
    )

    assert resposta.status_code == 200


def test_fora_da_demo_nada_disso_e_bloqueado(
    admin_logado: TestClient, novo_usuario: Callable[..., int]
) -> None:
    alvo = novo_usuario("operador", email="operador@demo.invalid")

    assert admin_logado.patch(f"{U}/{alvo}", json={"ativo": False}).status_code == 200
    redefinir = admin_logado.patch(f"{U}/{alvo}/senha", json={"senha_provisoria": "outra1234"})
    assert redefinir.status_code == 200
