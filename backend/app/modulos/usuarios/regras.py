"""Regras puras de cadastro: e-mail, senha, celular e nome. Sem FastAPI e sem banco.

Cada função devolve o valor normalizado ou levanta ValueError com uma mensagem curta em
português, que o Pydantic transforma no 422 padrão (campo + mensagem).
"""

import re

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TAMANHO_MINIMO_SENHA = 8
TAMANHO_MAXIMO_SENHA = 128


def normalizar_email(valor: str) -> str:
    email = valor.strip().lower()
    if len(email) > 254 or not _EMAIL.match(email):
        raise ValueError("Informe um e-mail válido")
    return email


def validar_senha(senha: str) -> str:
    """Mínimo de 8 caracteres, com pelo menos uma letra e um número."""
    if len(senha) < TAMANHO_MINIMO_SENHA:
        raise ValueError("A senha precisa ter pelo menos 8 caracteres")
    if len(senha) > TAMANHO_MAXIMO_SENHA:
        raise ValueError("A senha pode ter no máximo 128 caracteres")
    if not any(c.isalpha() for c in senha) or not any(c.isdigit() for c in senha):
        raise ValueError("A senha precisa ter pelo menos uma letra e um número")
    return senha


def normalizar_celular(valor: str) -> str:
    """Celular brasileiro em qualquer formato → E.164 (+5581999999999).

    Aceita "(81) 99999-9999", "81999999999", "081 99999-9999", "+55 81 99999-9999" e
    "5581999999999". O número nacional precisa ter DDD válido (11 a 99) e 9 dígitos
    começando por 9 (celular).
    """
    texto = valor.strip()
    digitos = re.sub(r"\D", "", texto)
    if texto.startswith("+"):
        if not digitos.startswith("55"):
            raise ValueError("Informe um celular do Brasil, com DDD")
        nacional = digitos[2:]
    elif len(digitos) == 13 and digitos.startswith("55"):
        nacional = digitos[2:]
    else:
        nacional = digitos.removeprefix("0")  # prefixo de operadora: 081...
    if not re.fullmatch(r"[1-9][1-9]9\d{8}", nacional):
        raise ValueError("Informe um celular válido com DDD, como (81) 99999-9999")
    return f"+55{nacional}"


def normalizar_nome(valor: str) -> str:
    nome = " ".join(valor.split())
    if not nome:
        raise ValueError("Informe o nome")
    if len(nome) < 2:
        raise ValueError("O nome precisa ter pelo menos 2 letras")
    if len(nome) > 80:
        raise ValueError("O nome pode ter no máximo 80 caracteres")
    return nome
