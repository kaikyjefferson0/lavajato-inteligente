"""O hub e os textos do bot como dependências: vivem em `app.state`, criados com a aplicação."""

from typing import Annotated

from fastapi import Depends, Request

from app.modulos.mensagens.textos import TipoDoBot
from app.modulos.tempo_real.hub import Hub


def obter_hub(request: Request) -> Hub:
    return request.app.state.hub


def obter_textos(request: Request) -> dict[TipoDoBot, str]:
    """Carregados e validados no lifespan (a API não sobe com o arquivo errado)."""
    return request.app.state.mensagens_bot


HubDep = Annotated[Hub, Depends(obter_hub)]
TextosDep = Annotated[dict[TipoDoBot, str], Depends(obter_textos)]
