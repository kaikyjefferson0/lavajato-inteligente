"""Troca de senha (PATCH /usuarios/eu/senha), senha provisória e GET /sessoes/atual."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import criar_app
from tests.conftest import SENHA_PADRAO, Linha, conectar_banco, entrar

SENHA = "/api/v1/usuarios/eu/senha"
EU = "/api/v1/usuarios/eu"
SESSAO = "/api/v1/sessoes/atual"


def _linha(banco: str, sql: str, parametros: tuple[object, ...] = ()) -> Linha:
    con = conectar_banco(banco)
    try:
        return con.execute(sql, parametros).fetchone()
    finally:
        con.close()


def _executar(banco: str, sql: str, parametros: tuple[object, ...] = ()) -> None:
    con = conectar_banco(banco)
    try:
        with con:
            con.execute(sql, parametros)
    finally:
        con.close()


@pytest.fixture
def operador_novo(cliente: TestClient, novo_usuario: Callable[..., int]) -> TestClient:
    """Admin logado que já criou um operador (davi@lavajato.com, senha provisória)."""
    novo_usuario("admin")
    entrar(cliente, "admin@exemplo.com")
    resposta = cliente.post(
        "/api/v1/usuarios/equipe",
        json={"nome": "Davi", "email": "davi@lavajato.com", "senha": "provisoria1"},
    )
    assert resposta.status_code == 201
    return cliente


def test_esquema_tem_a_coluna(banco_temporario: str, cliente: TestClient) -> None:
    coluna = _linha(
        banco_temporario,
        "SELECT data_type, column_default, is_nullable FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND table_name = 'usuarios' "
        "AND column_name = 'deve_trocar_senha'",
    )

    assert (coluna["data_type"], coluna["column_default"], coluna["is_nullable"]) == (
        "boolean",
        "false",
        "NO",
    )


def test_operador_criado_pelo_admin_nasce_com_troca_obrigatoria(
    operador_novo: TestClient,
) -> None:
    equipe = operador_novo.get("/api/v1/usuarios", params={"papel": "operador"}).json()["itens"]
    assert equipe[0]["deve_trocar_senha"] is True

    with TestClient(criar_app()) as operador:
        login = entrar(operador, "davi@lavajato.com", "provisoria1")
        eu = operador.get(EU)

    assert login["usuario"]["deve_trocar_senha"] is True
    assert login["destino"] == "/operador"
    assert eu.status_code == 200
    assert eu.json()["deve_trocar_senha"] is True


def test_cliente_e_admin_nao_precisam_trocar(
    cliente: TestClient, novo_usuario: Callable[..., int]
) -> None:
    novo_usuario("admin")

    assert entrar(cliente, "admin@exemplo.com")["usuario"]["deve_trocar_senha"] is False


def test_bloqueio_403_enquanto_nao_troca(operador_novo: TestClient) -> None:
    with TestClient(criar_app()) as operador:
        entrar(operador, "davi@lavajato.com", "provisoria1")

        bloqueada = operador.patch(EU, json={"nome": "Davi Novo"})
        assert bloqueada.status_code == 403
        assert bloqueada.json() == {
            "erro": {
                "codigo": "troca_de_senha_obrigatoria",
                "mensagem": "Crie uma nova senha para continuar",
            }
        }
        # As três liberadas: ler os próprios dados, trocar a senha e sair.
        assert operador.get(EU).status_code == 200
        assert operador.get(SESSAO).json()["usuario"]["deve_trocar_senha"] is True
        troca = operador.patch(
            SENHA, json={"senha_atual": "provisoria1", "senha_nova": "minhasenha9"}
        )
        assert troca.status_code == 200
        assert troca.json()["deve_trocar_senha"] is False
        # Liberado: a mesma rota agora funciona.
        assert operador.patch(EU, json={"nome": "Davi Novo"}).status_code == 200
        assert operador.delete(SESSAO).status_code == 204


def test_logout_funciona_com_a_troca_pendente(operador_novo: TestClient) -> None:
    with TestClient(criar_app()) as operador:
        entrar(operador, "davi@lavajato.com", "provisoria1")

        assert operador.delete(SESSAO).status_code == 204
        assert operador.get(EU).status_code == 401


def test_troca_com_sucesso(
    cliente: TestClient, novo_usuario: Callable[..., int], banco_temporario: str
) -> None:
    novo_usuario()
    entrar(cliente, "cliente@exemplo.com")

    resposta = cliente.patch(SENHA, json={"senha_atual": SENHA_PADRAO, "senha_nova": "novasenha7"})

    assert resposta.status_code == 200
    assert resposta.json()["deve_trocar_senha"] is False
    assert cliente.get(EU).status_code == 200  # a sessão atual continua valendo
    with TestClient(criar_app()) as outro:
        falha = outro.post(
            "/api/v1/sessoes", json={"email": "cliente@exemplo.com", "senha": SENHA_PADRAO}
        )
        assert falha.status_code == 401
        entrar(outro, "cliente@exemplo.com", "novasenha7")


def test_troca_encerra_as_outras_sessoes(
    cliente: TestClient, novo_usuario: Callable[..., int], banco_temporario: str
) -> None:
    usuario_id = novo_usuario()
    entrar(cliente, "cliente@exemplo.com")
    with TestClient(criar_app()) as celular, TestClient(criar_app()) as tablet:
        entrar(celular, "cliente@exemplo.com")
        entrar(tablet, "cliente@exemplo.com")

        cliente.patch(SENHA, json={"senha_atual": SENHA_PADRAO, "senha_nova": "novasenha7"})

        assert celular.get(EU).status_code == 401
        assert tablet.get(EU).status_code == 401
    assert cliente.get(EU).status_code == 200
    sessoes = _linha(
        banco_temporario, "SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id = %s", (usuario_id,)
    )
    assert sessoes["n"] == 1


def test_senha_atual_errada_da_422_e_conta_no_limite(
    cliente: TestClient, novo_usuario: Callable[..., int]
) -> None:
    novo_usuario()
    entrar(cliente, "cliente@exemplo.com")
    errada = {"senha_atual": "naoeessa1", "senha_nova": "novasenha7"}

    resposta = cliente.patch(SENHA, json=errada)

    assert resposta.status_code == 422
    assert resposta.json()["erro"] == {
        "codigo": "senha_atual_incorreta",
        "mensagem": "A senha atual não confere",
    }
    assert [cliente.patch(SENHA, json=errada).status_code for _ in range(4)] == [422] * 4
    # 5 falhas: a 6ª tentativa (mesmo certa) e o login ficam bloqueados (mesma chave e-mail+IP).
    certa = cliente.patch(SENHA, json={"senha_atual": SENHA_PADRAO, "senha_nova": "novasenha7"})
    assert certa.status_code == 429
    login = cliente.post(
        "/api/v1/sessoes", json={"email": "cliente@exemplo.com", "senha": SENHA_PADRAO}
    )
    assert login.status_code == 429


@pytest.mark.parametrize(
    ("senha_nova", "mensagem"),
    [
        ("curta1", "pelo menos 8 caracteres"),
        ("somenteletras", "uma letra e um número"),
        ("123456789", "uma letra e um número"),
    ],
)
def test_senha_nova_fraca_da_422(
    cliente: TestClient, novo_usuario: Callable[..., int], senha_nova: str, mensagem: str
) -> None:
    novo_usuario()
    entrar(cliente, "cliente@exemplo.com")

    resposta = cliente.patch(SENHA, json={"senha_atual": SENHA_PADRAO, "senha_nova": senha_nova})

    assert resposta.status_code == 422
    erro = resposta.json()["erro"]
    assert erro["codigo"] == "dados_invalidos"
    assert erro["detalhes"][0]["campo"] == "body.senha_nova"
    assert mensagem in erro["detalhes"][0]["mensagem"]


def test_senha_nova_igual_a_atual_da_422(
    cliente: TestClient, novo_usuario: Callable[..., int]
) -> None:
    novo_usuario()
    entrar(cliente, "cliente@exemplo.com")

    resposta = cliente.patch(SENHA, json={"senha_atual": SENHA_PADRAO, "senha_nova": SENHA_PADRAO})

    assert resposta.status_code == 422
    assert resposta.json()["erro"]["codigo"] == "senha_nova_igual"


def test_troca_sem_sessao_da_401(cliente: TestClient) -> None:
    resposta = cliente.patch(SENHA, json={"senha_atual": "x", "senha_nova": "novasenha7"})

    assert resposta.status_code == 401


# --- GET /sessoes/atual -----------------------------------------------------------------------


def test_sessoes_atual_sem_sessao_e_200(cliente: TestClient) -> None:
    resposta = cliente.get(SESSAO)

    assert resposta.status_code == 200
    assert resposta.json() == {"autenticado": False, "usuario": None}


def test_sessoes_atual_com_sessao(cliente: TestClient, novo_usuario: Callable[..., int]) -> None:
    usuario_id = novo_usuario(nome="Ana")
    entrar(cliente, "cliente@exemplo.com")

    corpo = cliente.get(SESSAO).json()

    assert corpo["autenticado"] is True
    assert corpo["usuario"]["id"] == usuario_id
    assert corpo["usuario"]["nome"] == "Ana"
    assert corpo["usuario"]["papel"] == "cliente"


@pytest.mark.parametrize("motivo", ["expirada", "desativado", "inventado"])
def test_sessoes_atual_com_sessao_invalida_e_200_e_apaga_o_cookie(
    cliente: TestClient,
    novo_usuario: Callable[..., int],
    banco_temporario: str,
    motivo: str,
) -> None:
    novo_usuario()
    entrar(cliente, "cliente@exemplo.com")
    if motivo == "expirada":
        passado = (datetime.now(UTC) - timedelta(minutes=1)).isoformat(timespec="seconds")
        _executar(banco_temporario, "UPDATE sessoes SET expira_em = %s", (passado,))
    elif motivo == "desativado":
        _executar(banco_temporario, "UPDATE usuarios SET ativo = FALSE")
    else:
        cliente.cookies.clear()
        cliente.cookies.set("sessao", "token-que-nao-existe")

    resposta = cliente.get(SESSAO)

    assert resposta.status_code == 200
    assert resposta.json() == {"autenticado": False, "usuario": None}
    assert "max-age=0" in resposta.headers["set-cookie"].lower()


# --- senha_atual opcional na troca obrigatória ------------------------------------------------


def test_troca_obrigatoria_sem_senha_atual(operador_novo: TestClient) -> None:
    with TestClient(criar_app()) as operador:
        entrar(operador, "davi@lavajato.com", "provisoria1")

        resposta = operador.patch(SENHA, json={"senha_nova": "minhasenha9"})

        assert resposta.status_code == 200
        assert resposta.json()["deve_trocar_senha"] is False
    with TestClient(criar_app()) as outro:
        entrar(outro, "davi@lavajato.com", "minhasenha9")


def test_troca_obrigatoria_ignora_senha_atual_e_nao_conta_no_limite(
    operador_novo: TestClient,
) -> None:
    with TestClient(criar_app()) as operador:
        entrar(operador, "davi@lavajato.com", "provisoria1")

        resposta = operador.patch(
            SENHA, json={"senha_atual": "qualquercoisa1", "senha_nova": "minhasenha9"}
        )

        assert resposta.status_code == 200


def test_troca_obrigatoria_recusa_repetir_a_provisoria(operador_novo: TestClient) -> None:
    with TestClient(criar_app()) as operador:
        entrar(operador, "davi@lavajato.com", "provisoria1")

        resposta = operador.patch(SENHA, json={"senha_nova": "provisoria1"})

        assert resposta.status_code == 422
        assert resposta.json()["erro"]["codigo"] == "senha_nova_igual"
        assert operador.get(EU).json()["deve_trocar_senha"] is True


@pytest.mark.parametrize(
    "corpo", [{"senha_nova": "novasenha7"}, {"senha_atual": "", "senha_nova": "novasenha7"}]
)
def test_troca_voluntaria_continua_exigindo_a_senha_atual(
    cliente: TestClient, novo_usuario: Callable[..., int], corpo: dict[str, str]
) -> None:
    novo_usuario()
    entrar(cliente, "cliente@exemplo.com")

    resposta = cliente.patch(SENHA, json=corpo)

    assert resposta.status_code == 422
    erro = resposta.json()["erro"]
    assert erro["codigo"] == "dados_invalidos"
    assert erro["detalhes"] == [{"campo": "body.senha_atual", "mensagem": "Informe a senha atual"}]
