"""Regras puras: celular E.164, senha, e-mail, nome, hash de senha e limite de tentativas."""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.seguranca import gerar_hash_senha, hash_token, verificar_senha
from app.modulos.autenticacao.limite import LimiteTentativas
from app.modulos.usuarios.regras import (
    normalizar_celular,
    normalizar_email,
    normalizar_nome,
    validar_senha,
)


@pytest.mark.parametrize(
    "entrada",
    [
        "(81) 99999-9999",
        "81999999999",
        "81 9 9999-9999",
        "081 99999-9999",
        "+55 81 99999-9999",
        "+5581999999999",
        "5581999999999",
        " (81)99999.9999 ",
    ],
)
def test_celular_em_qualquer_formato_vira_e164(entrada: str) -> None:
    assert normalizar_celular(entrada) == "+5581999999999"


@pytest.mark.parametrize(
    "entrada",
    [
        "",
        "99999-9999",  # sem DDD
        "(81) 3333-4444",  # fixo
        "(01) 99999-9999",  # DDD inválido
        "(10) 99999-9999",  # DDD inválido
        "(81) 89999-9999",  # celular começa por 9
        "+1 415 555 0100",  # fora do Brasil
        "+55 81 99999-99999",  # dígito a mais
        "abc",
    ],
)
def test_celular_invalido_e_recusado(entrada: str) -> None:
    with pytest.raises(ValueError, match="celular"):
        normalizar_celular(entrada)


@pytest.mark.parametrize("senha", ["senha123", "A1bcdefg", "lavagem 2026", "ção12345"])
def test_senha_valida(senha: str) -> None:
    assert validar_senha(senha) == senha


@pytest.mark.parametrize(
    ("senha", "mensagem"),
    [
        ("abc1234", "8 caracteres"),
        ("abcdefgh", "letra e um número"),
        ("12345678", "letra e um número"),
        ("a1" * 65, "no máximo 128"),
    ],
)
def test_senha_invalida(senha: str, mensagem: str) -> None:
    with pytest.raises(ValueError, match=mensagem):
        validar_senha(senha)


def test_email_e_guardado_em_minusculas() -> None:
    assert normalizar_email("  Ana.Silva@Exemplo.COM ") == "ana.silva@exemplo.com"


@pytest.mark.parametrize("email", ["", "ana", "ana@", "@exemplo.com", "ana@exemplo", "a b@c.com"])
def test_email_invalido(email: str) -> None:
    with pytest.raises(ValueError, match="e-mail"):
        normalizar_email(email)


def test_nome_tira_espacos_extras() -> None:
    assert normalizar_nome("  Ana   Maria  ") == "Ana Maria"


def test_hash_de_senha_scrypt() -> None:
    salvo = gerar_hash_senha("senha123")

    algoritmo, n, r, p, salt, derivada = salvo.split("$")
    assert (algoritmo, n, r, p) == ("scrypt", "16384", "8", "1")
    assert salt and derivada
    assert verificar_senha("senha123", salvo)
    assert not verificar_senha("senha124", salvo)
    assert gerar_hash_senha("senha123") != salvo  # salt aleatório


@pytest.mark.parametrize("salvo", ["", "texto", "bcrypt$1$2$3$a$b", "scrypt$x$8$1$a$b"])
def test_hash_malformado_nunca_autentica(salvo: str) -> None:
    assert not verificar_senha("senha123", salvo)


def test_hash_do_token_e_sha256() -> None:
    assert len(hash_token("abc")) == 64
    assert hash_token("abc") == hash_token("abc") != hash_token("abd")


def test_limite_de_tentativas_na_janela() -> None:
    limite = LimiteTentativas(maximo=5, janela=timedelta(minutes=15))
    inicio = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)

    for minuto in range(5):
        assert limite.segundos_de_espera("k", inicio + timedelta(minutes=minuto)) == 0
        limite.registrar_falha("k", inicio + timedelta(minutes=minuto))

    agora = inicio + timedelta(minutes=5)
    assert limite.segundos_de_espera("k", agora) == 10 * 60
    assert limite.segundos_de_espera("outra", agora) == 0
    # A primeira falha vence aos 15 min: abre uma vaga.
    assert limite.segundos_de_espera("k", inicio + timedelta(minutes=15)) == 0

    limite.limpar("k")
    assert limite.segundos_de_espera("k", agora) == 0
