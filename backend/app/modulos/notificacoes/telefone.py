"""Telefone no formato da Cloud API: E.164 sem o "+" (5581999999999).

Só celular brasileiro: DDI 55, DDD (11 a 99) e 9 dígitos começando por 9. O banco guarda o
celular como "+5581999999999" (normalizado no cadastro); um número fora disso não é enviado.
"""

import re

_CELULAR_BR = re.compile(r"55[1-9][1-9]9\d{8}")


def para_whatsapp(celular: str | None) -> str | None:
    """ "+55 (81) 99999-9999" → "5581999999999"; None se não for um celular brasileiro."""
    if not celular:
        return None
    digitos = re.sub(r"\D", "", celular)
    return digitos if _CELULAR_BR.fullmatch(digitos) else None
