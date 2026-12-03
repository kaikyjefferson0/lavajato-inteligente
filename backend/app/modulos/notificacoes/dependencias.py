"""O despachante do WhatsApp como dependência: vive em `app.state.whatsapp`."""

from typing import Annotated

from fastapi import Depends, Request

from app.modulos.notificacoes.envio import Despachante


def obter_despachante(request: Request) -> Despachante:
    return request.app.state.whatsapp


DespachanteDep = Annotated[Despachante, Depends(obter_despachante)]
