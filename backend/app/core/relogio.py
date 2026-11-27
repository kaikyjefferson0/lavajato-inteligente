"""O "agora" das rotas de negócio, como dependência do FastAPI.

As regras puras recebem o horário por parâmetro; as rotas o pegam daqui. Os testes trocam o
relógio por um fixo com `app.dependency_overrides[agora] = lambda: MOMENTO`, então nenhum teste
de agenda, janela ou tolerância depende do relógio real (e não fica instável na virada do dia).
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends


def agora() -> datetime:
    """Momento atual em UTC, sem microssegundos (o mesmo formato gravado no banco)."""
    return datetime.now(UTC).replace(microsecond=0)


AgoraDep = Annotated[datetime, Depends(agora)]
