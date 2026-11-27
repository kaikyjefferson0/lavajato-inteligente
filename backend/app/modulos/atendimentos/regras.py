"""Regras puras dos dados do atendimento: placa, modelo e horário. Sem FastAPI e sem banco."""

import re
from datetime import time

# Antigo: ABC1234. Mercosul: ABC1D23 (a 5ª posição vira letra).
_PLACA = re.compile(r"^[A-Z]{3}[0-9][A-Z0-9][0-9]{2}$")
_HORARIO = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")


def normalizar_placa(valor: str) -> str:
    """Maiúsculas, sem hífen nem espaço; aceita o padrão antigo e o Mercosul."""
    placa = re.sub(r"[\s-]", "", valor).upper()
    if not _PLACA.fullmatch(placa):
        raise ValueError("Informe uma placa válida, como ABC1D23 ou ABC1234")
    return placa


def trecho_de_placa(valor: str) -> str:
    """Parte de uma placa digitada na busca: maiúsculas, só letras e números ("abc-1" → "ABC1")."""
    return re.sub(r"[^A-Z0-9]", "", valor.upper())


def normalizar_modelo(valor: str) -> str:
    modelo = " ".join(valor.split())
    if len(modelo) < 2:
        raise ValueError("Informe o modelo do carro")
    if len(modelo) > 60:
        raise ValueError("O modelo pode ter no máximo 60 caracteres")
    return modelo


def converter_horario(valor: object) -> time:
    """ "HH:MM" (como na grade) → time. Segundos e outros formatos são recusados."""
    if not isinstance(valor, str) or not _HORARIO.fullmatch(valor):
        raise ValueError("Informe o horário no formato HH:MM")
    return time.fromisoformat(valor)


def horario_texto(horario: time) -> str:
    """time → "HH:MM", o formato da grade, da API e de `horario_agendado`."""
    return horario.strftime("%H:%M")
