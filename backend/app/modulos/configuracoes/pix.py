"""Chave PIX do lava-jato (seção 13): validação por tipo, normalização e formatação. Regra pura.

A chave é guardada normalizada (o que o banco do cliente aceita colar): celular em E.164
(`+5581999999999`), e-mail em minúsculas, CPF/CNPJ só com os dígitos e a aleatória (EVP) em
minúsculas. Para o texto da mensagem, `formatar_chave` põe a pontuação de volta.
"""

import re
from dataclasses import dataclass
from typing import Literal, get_args

from app.modulos.usuarios.regras import normalizar_celular, normalizar_email, normalizar_nome

type TipoPix = Literal["celular", "email", "cpf_cnpj", "aleatoria"]
TIPOS_PIX: tuple[str, ...] = get_args(TipoPix.__value__)

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


@dataclass(frozen=True)
class Pix:
    chave: str  # normalizada
    tipo: TipoPix
    nome: str  # quem recebe


def _digitos_verificadores_ok(digitos: str, pesos: list[list[int]]) -> bool:
    base = len(digitos) - len(pesos)
    for posicao, pesos_do_digito in enumerate(pesos):
        corpo = digitos[: base + posicao]
        soma = sum(int(d) * p for d, p in zip(corpo, pesos_do_digito, strict=True))
        resto = soma % 11
        esperado = 0 if resto < 2 else 11 - resto
        if int(digitos[base + posicao]) != esperado:
            return False
    return True


def cpf_valido(digitos: str) -> bool:
    if not re.fullmatch(r"\d{11}", digitos) or len(set(digitos)) == 1:
        return False
    return _digitos_verificadores_ok(digitos, [list(range(10, 1, -1)), list(range(11, 1, -1))])


def cnpj_valido(digitos: str) -> bool:
    if not re.fullmatch(r"\d{14}", digitos) or len(set(digitos)) == 1:
        return False
    primeiro = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    return _digitos_verificadores_ok(digitos, [primeiro, [6, *primeiro]])


def normalizar_chave(tipo: str, valor: str) -> str:
    """A chave normalizada, ou ValueError com a mensagem para o campo."""
    texto = valor.strip()
    if not texto:
        raise ValueError("Informe a chave PIX")
    match tipo:
        case "celular":
            try:
                return normalizar_celular(texto)
            except ValueError:
                raise ValueError(
                    "Informe um celular válido com DDD, como (81) 99999-9999"
                ) from None
        case "email":
            return normalizar_email(texto)
        case "cpf_cnpj":
            digitos = re.sub(r"[.\-/\s]", "", texto)
            if (len(digitos) == 11 and cpf_valido(digitos)) or (
                len(digitos) == 14 and cnpj_valido(digitos)
            ):
                return digitos
            raise ValueError("Informe um CPF ou CNPJ válido")
        case "aleatoria":
            chave = texto.lower()
            if not _UUID.match(chave):
                raise ValueError(
                    "Informe a chave aleatória completa, como 123e4567-e89b-12d3-a456-426614174000"
                )
            return chave
    raise ValueError("Escolha o tipo da chave PIX")


def validar_nome(valor: str) -> str:
    """Nome de quem recebe o PIX: as mesmas regras do nome da conta (2 a 80 caracteres)."""
    try:
        return normalizar_nome(valor)
    except ValueError:
        raise ValueError("Informe o nome de quem recebe o PIX (de 2 a 80 letras)") from None


def formatar_chave(pix: Pix) -> str:
    """A chave com pontuação, para ler na mensagem. O "Copiar" usa a chave normalizada."""
    chave = pix.chave
    if pix.tipo == "celular" and re.fullmatch(r"\+55\d{11}", chave):
        return f"({chave[3:5]}) {chave[5:10]}-{chave[10:]}"
    if pix.tipo == "cpf_cnpj" and len(chave) == 11:
        return f"{chave[:3]}.{chave[3:6]}.{chave[6:9]}-{chave[9:]}"
    if pix.tipo == "cpf_cnpj" and len(chave) == 14:
        return f"{chave[:2]}.{chave[2:5]}.{chave[5:8]}/{chave[8:12]}-{chave[12:]}"
    return chave
