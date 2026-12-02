"""Cadastro público, dados próprios, gestão da equipe, autorização por papel e admin inicial."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import DictRow
from pydantic import SecretStr

from app.core.config import settings
from app.core.seguranca import verificar_senha
from app.main import criar_app
from app.modulos.usuarios.admin_inicial import ErroAdminInicial, garantir_admin_inicial
from tests.conftest import SENHA_PADRAO, Linha, conectar_banco, entrar

USUARIOS = "/api/v1/usuarios"
EU = "/api/v1/usuarios/eu"
EQUIPE = "/api/v1/usuarios/equipe"

CADASTRO: dict[str, Any] = {
    "nome": "  Carla   Souza ",
    "email": "Carla@Exemplo.com",
    "celular": "(81) 98888-7777",
    "senha": "lavagem2026",
    "whatsapp_consentimento": True,
}


def _linha(banco: str, sql: str, parametros: tuple[object, ...] = ()) -> Linha:
    con = conectar_banco(banco)
    try:
        return con.execute(sql, parametros).fetchone()
    finally:
        con.close()


# --- cadastro público ---------------------------------------------------------------------


def test_cadastro_cria_cliente_ja_logado(cliente: TestClient, banco_temporario: str) -> None:
    resposta = cliente.post(USUARIOS, json=CADASTRO)

    assert resposta.status_code == 201
    corpo = resposta.json()
    assert corpo["destino"] == "/cliente"
    assert corpo["usuario"]["nome"] == "Carla Souza"
    assert corpo["usuario"]["papel"] == "cliente"
    assert "httponly" in resposta.headers["set-cookie"].lower()

    eu = cliente.get(EU).json()
    assert eu == {
        "id": corpo["usuario"]["id"],
        "nome": "Carla Souza",
        "email": "carla@exemplo.com",
        "celular": "+5581988887777",
        "whatsapp_consentimento": True,
        "papel": "cliente",
        "ativo": True,
        "deve_trocar_senha": False,
    }
    linha = _linha(banco_temporario, "SELECT * FROM usuarios WHERE id = %s", (eu["id"],))
    assert linha["senha_hash"].startswith("scrypt$16384$8$1$")
    assert verificar_senha("lavagem2026", linha["senha_hash"])
    assert linha["whatsapp_consentimento_em"] is not None


@pytest.mark.parametrize("papel", ["admin", "operador"])
def test_papel_no_corpo_do_cadastro_e_ignorado(cliente: TestClient, papel: str) -> None:
    resposta = cliente.post(USUARIOS, json=CADASTRO | {"papel": papel})

    assert resposta.status_code == 201
    assert resposta.json()["usuario"]["papel"] == "cliente"
    assert cliente.get(EU).json()["papel"] == "cliente"


def test_email_repetido_da_409(cliente: TestClient) -> None:
    cliente.post(USUARIOS, json=CADASTRO)

    resposta = cliente.post(USUARIOS, json=CADASTRO | {"email": "  CARLA@exemplo.com"})

    assert resposta.status_code == 409
    assert resposta.json()["erro"]["codigo"] == "email_em_uso"


def test_consentimento_e_opcional_e_comeca_desligado(cliente: TestClient) -> None:
    sem_consentimento = {k: v for k, v in CADASTRO.items() if k != "whatsapp_consentimento"}

    cliente.post(USUARIOS, json=sem_consentimento)

    assert cliente.get(EU).json()["whatsapp_consentimento"] is False


@pytest.mark.parametrize(
    ("campo", "valor", "mensagem"),
    [
        ("senha", "curta1", "pelo menos 8 caracteres"),
        ("senha", "somenteletras", "uma letra e um número"),
        ("senha", "12345678", "uma letra e um número"),
        ("email", "sem-arroba.com", "e-mail válido"),
        ("celular", "9999-9999", "celular válido"),
        ("celular", "(81) 3333-4444", "celular válido"),
        ("nome", " ", "Informe o nome"),
    ],
)
def test_dados_invalidos_dao_422_no_formato_padrao(
    cliente: TestClient, campo: str, valor: str, mensagem: str
) -> None:
    resposta = cliente.post(USUARIOS, json=CADASTRO | {campo: valor})

    assert resposta.status_code == 422
    erro = resposta.json()["erro"]
    assert erro["codigo"] == "dados_invalidos"
    [detalhe] = erro["detalhes"]
    assert detalhe["campo"] == f"body.{campo}"
    assert mensagem in detalhe["mensagem"]
    assert not detalhe["mensagem"].startswith("Value error")


def test_campo_obrigatorio_faltando_da_422(cliente: TestClient) -> None:
    resposta = cliente.post(USUARIOS, json={"email": "a@b.com"})

    assert resposta.status_code == 422
    campos = {d["campo"] for d in resposta.json()["erro"]["detalhes"]}
    assert campos == {"body.nome", "body.celular", "body.senha"}


# --- dados próprios -------------------------------------------------------------------------


def test_cliente_atualiza_nome_celular_e_consentimento(
    cliente: TestClient, banco_temporario: str
) -> None:
    cliente.post(USUARIOS, json=CADASTRO)

    resposta = cliente.patch(
        EU,
        json={"nome": "Carla S.", "celular": "+55 81 97777-6666", "whatsapp_consentimento": False},
    )

    assert resposta.status_code == 200
    assert resposta.json()["nome"] == "Carla S."
    assert resposta.json()["celular"] == "+5581977776666"
    assert resposta.json()["whatsapp_consentimento"] is False
    linha = _linha(banco_temporario, "SELECT whatsapp_consentimento_em FROM usuarios")
    assert linha["whatsapp_consentimento_em"] is None


def test_atualizar_so_um_campo_mantem_os_outros(cliente: TestClient) -> None:
    cliente.post(USUARIOS, json=CADASTRO)

    resposta = cliente.patch(EU, json={"nome": "Carla Nova"})

    assert resposta.json()["celular"] == "+5581988887777"
    assert resposta.json()["whatsapp_consentimento"] is True


@pytest.mark.parametrize("campo", ["papel", "ativo", "email"])
def test_nao_da_para_mudar_papel_ativo_ou_email_pelo_eu(cliente: TestClient, campo: str) -> None:
    cliente.post(USUARIOS, json=CADASTRO)
    antes = cliente.get(EU).json()

    cliente.patch(EU, json={campo: {"papel": "admin", "ativo": False, "email": "x@y.com"}[campo]})

    assert cliente.get(EU).json() == antes


# --- gestão da equipe (admin) ------------------------------------------------------------------


@pytest.fixture
def admin(cliente: TestClient, novo_usuario: Callable[..., int]) -> TestClient:
    novo_usuario("admin", nome="Dono")
    entrar(cliente, "admin@exemplo.com")
    return cliente


def test_admin_cria_operador_que_consegue_entrar(admin: TestClient) -> None:
    resposta = admin.post(
        EQUIPE,
        json={
            "nome": "Davi",
            "email": "Davi@Lavajato.com",
            "senha": "provisoria1",
            "papel": "admin",
        },
    )

    assert resposta.status_code == 201
    assert resposta.json()["papel"] == "operador"
    assert resposta.json()["email"] == "davi@lavajato.com"
    with TestClient(criar_app()) as outro:
        assert entrar(outro, "davi@lavajato.com", "provisoria1")["destino"] == "/operador"


def test_lista_de_usuarios_em_ordem_alfabetica_com_acentos(
    admin: TestClient, novo_usuario: Callable[..., int]
) -> None:
    """Ordem do português, igual no Docker e no Neon (collation ICU pt-BR), e não por código."""
    for i, nome in enumerate(["Zé", "érica", "Bruno", "Álvaro"]):
        novo_usuario("operador", email=f"op{i}@exemplo.com", nome=nome)

    resposta = admin.get(USUARIOS, params={"papel": "operador"})

    assert [u["nome"] for u in resposta.json()["itens"]] == ["Álvaro", "Bruno", "érica", "Zé"]


def test_admin_lista_operadores(admin: TestClient, novo_usuario: Callable[..., int]) -> None:
    novo_usuario("operador", email="op1@exemplo.com", nome="Bruno")
    novo_usuario("operador", email="op2@exemplo.com", nome="Alice")
    novo_usuario("cliente")

    resposta = admin.get(USUARIOS, params={"papel": "operador"})

    assert resposta.status_code == 200
    assert [u["nome"] for u in resposta.json()["itens"]] == ["Alice", "Bruno"]


def test_operador_desativado_perde_o_acesso_na_hora(
    admin: TestClient, novo_usuario: Callable[..., int], banco_temporario: str
) -> None:
    operador_id = novo_usuario("operador")
    with TestClient(criar_app()) as operador:
        entrar(operador, "operador@exemplo.com")
        assert operador.get(EU).status_code == 200

        resposta = admin.patch(f"{USUARIOS}/{operador_id}", json={"ativo": False})

        assert resposta.status_code == 200
        assert resposta.json()["ativo"] is False
        assert operador.get(EU).status_code == 401
        sessoes = _linha(
            banco_temporario,
            "SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id = %s",
            (operador_id,),
        )
        assert sessoes["n"] == 0
        # Nem com a senha certa ele entra de novo enquanto estiver desativado.
        falha = operador.post(
            "/api/v1/sessoes", json={"email": "operador@exemplo.com", "senha": SENHA_PADRAO}
        )
        assert falha.status_code == 401

    assert admin.patch(f"{USUARIOS}/{operador_id}", json={"ativo": True}).json()["ativo"] is True
    with TestClient(criar_app()) as operador:
        assert entrar(operador, "operador@exemplo.com")["destino"] == "/operador"


def test_admin_nao_desativa_a_si_mesmo(admin: TestClient) -> None:
    eu = admin.get(EU).json()

    resposta = admin.patch(f"{USUARIOS}/{eu['id']}", json={"ativo": False})

    assert resposta.status_code == 409
    assert resposta.json()["erro"]["codigo"] == "desativar_a_si_mesmo"
    assert admin.get(EU).status_code == 200


def test_usuario_inexistente_da_404(admin: TestClient) -> None:
    resposta = admin.patch(f"{USUARIOS}/9999", json={"ativo": False})

    assert resposta.status_code == 404


# --- autorização por papel ---------------------------------------------------------------------

ROTAS_DE_ADMIN = [
    ("GET", USUARIOS, None),
    ("POST", EQUIPE, {"nome": "X", "email": "x@x.com", "senha": "senha1234"}),
    ("PATCH", f"{USUARIOS}/1", {"ativo": False}),
]


@pytest.mark.parametrize("papel", ["cliente", "operador"])
@pytest.mark.parametrize(("metodo", "rota", "corpo"), ROTAS_DE_ADMIN)
def test_cliente_e_operador_recebem_403_nas_rotas_de_admin(
    cliente: TestClient,
    novo_usuario: Callable[..., int],
    papel: str,
    metodo: str,
    rota: str,
    corpo: dict[str, Any] | None,
) -> None:
    novo_usuario(papel)
    entrar(cliente, f"{papel}@exemplo.com")

    resposta = cliente.request(metodo, rota, json=corpo)

    assert resposta.status_code == 403
    assert resposta.json()["erro"]["codigo"] == "sem_permissao"


@pytest.mark.parametrize(("metodo", "rota", "corpo"), ROTAS_DE_ADMIN)
def test_sem_sessao_rotas_de_admin_dao_401(
    cliente: TestClient, metodo: str, rota: str, corpo: dict[str, Any] | None
) -> None:
    assert cliente.request(metodo, rota, json=corpo).status_code == 401


# --- admin inicial -----------------------------------------------------------------------------


@pytest.fixture
def com_admin_no_ambiente(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ADMIN_EMAIL", "Dono@Lavajato.com")
    monkeypatch.setattr(settings, "ADMIN_SENHA", SecretStr("donoforte1"))


@pytest.mark.usefixtures("com_admin_no_ambiente")
def test_admin_inicial_e_criado_na_subida(banco_temporario: str) -> None:
    with TestClient(criar_app()) as http:
        corpo = entrar(http, "dono@lavajato.com", "donoforte1")

    assert corpo["destino"] == "/admin"


@pytest.mark.usefixtures("com_admin_no_ambiente")
def test_admin_inicial_nao_e_recriado_nem_tem_a_senha_trocada(
    banco_temporario: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(criar_app()):
        pass
    monkeypatch.setattr(settings, "ADMIN_EMAIL", "outro@lavajato.com")
    monkeypatch.setattr(settings, "ADMIN_SENHA", SecretStr("outrasenha9"))

    with TestClient(criar_app()) as http:
        entrar(http, "dono@lavajato.com", "donoforte1")
        falha = http.post(
            "/api/v1/sessoes", json={"email": "outro@lavajato.com", "senha": "outrasenha9"}
        )

    assert falha.status_code == 401
    admins = _linha(banco_temporario, "SELECT COUNT(*) AS n FROM usuarios WHERE papel = 'admin'")
    assert admins["n"] == 1


def test_sem_variaveis_nao_cria_admin_e_avisa(
    banco_temporario: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING), TestClient(criar_app()):
        pass

    assert _linha(banco_temporario, "SELECT COUNT(*) AS n FROM usuarios")["n"] == 0
    assert "ADMIN_EMAIL" in caplog.text


@pytest.mark.parametrize(
    ("email", "senha", "mensagem"),
    [("dono@lavajato.com", "fraca", "8 caracteres"), ("nao-e-email", "donoforte1", "e-mail")],
)
def test_admin_inicial_invalido_impede_a_subida(
    banco_temporario: str, email: str, senha: str, mensagem: str
) -> None:
    config = settings.model_copy(update={"ADMIN_EMAIL": email, "ADMIN_SENHA": SecretStr(senha)})
    con = _banco_migrado(banco_temporario)
    try:
        with pytest.raises(ErroAdminInicial, match=mensagem):
            garantir_admin_inicial(con, config, datetime.now(UTC))
    finally:
        con.close()


def test_admin_inicial_nao_promove_conta_existente(
    banco_temporario: str, novo_usuario: Callable[..., int]
) -> None:
    con = _banco_migrado(banco_temporario)
    try:
        con.execute(
            "INSERT INTO usuarios (nome, email, celular, senha_hash, papel, criado_em, "
            "atualizado_em) VALUES ('C', 'dono@lavajato.com', '+5581999999999', 'x', 'cliente', "
            "'2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
        )
        con.commit()
        config = settings.model_copy(
            update={"ADMIN_EMAIL": "dono@lavajato.com", "ADMIN_SENHA": SecretStr("donoforte1")}
        )
        with pytest.raises(ErroAdminInicial, match="outra conta"):
            garantir_admin_inicial(con, config, datetime.now(UTC))
        papel = con.execute("SELECT papel FROM usuarios").fetchone()["papel"]
    finally:
        con.close()
    assert papel == "cliente"


def _banco_migrado(banco: str) -> psycopg.Connection[DictRow]:
    """O banco da execução (já migrado e zerado), com autocommit como no app."""
    return conectar_banco(banco, autocommit=True)


@pytest.mark.parametrize(
    ("papeis_da_rota", "papel", "status"),
    [
        (("operador",), "admin", 200),
        (("operador",), "operador", 200),
        (("operador",), "cliente", 403),
        (("cliente",), "cliente", 200),
        (("cliente",), "admin", 403),
        (("cliente",), "operador", 403),
        (("admin",), "operador", 403),
    ],
)
def test_exigir_papel_admin_contem_operador_mas_nao_cliente(
    banco_temporario: str,
    novo_usuario: Callable[..., int],
    papeis_da_rota: tuple[str, ...],
    papel: str,
    status: int,
) -> None:
    from fastapi import Depends

    from app.modulos.autenticacao.dependencias import exigir_papel

    app = criar_app()

    @app.get("/api/v1/_teste/papel", dependencies=[Depends(exigir_papel(*papeis_da_rota))])
    def rota() -> dict[str, str]:
        return {"ok": "sim"}

    with TestClient(app) as http:
        novo_usuario(papel)
        entrar(http, f"{papel}@exemplo.com")
        assert http.get("/api/v1/_teste/papel").status_code == status
