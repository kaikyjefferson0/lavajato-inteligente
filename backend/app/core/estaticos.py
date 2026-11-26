"""Entrega do front compilado (React) pelo próprio FastAPI, num serviço só.

- Arquivo que existe em dist/ (ex.: /assets/index-abc.js, /favicon.svg) é entregue como está.
- Qualquer outro GET fora de /api devolve index.html: o React Router resolve a rota.
- /api/* NUNCA cai no index.html: rota inexistente da API é 404 no erro padrão.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

CACHE_INDEX = "no-cache"
CACHE_ASSETS = "public, max-age=31536000, immutable"


def _arquivo_dentro(pasta: Path, caminho: str) -> Path | None:
    """Resolve `caminho` dentro de `pasta`, recusando qualquer saída (../)."""
    if not caminho:
        return None
    alvo = (pasta / caminho).resolve()
    if not alvo.is_relative_to(pasta) or not alvo.is_file():
        return None
    return alvo


def registrar_front(app: FastAPI, pasta: Path) -> bool:
    """Registra a rota coringa do front. Devolve False se não houver build (desenvolvimento)."""
    pasta = pasta.resolve()
    index = pasta / "index.html"
    if not index.is_file():
        return False

    @app.get("/{caminho:path}", include_in_schema=False)
    def front(caminho: str) -> FileResponse:
        if caminho == "api" or caminho.startswith("api/"):
            raise HTTPException(status_code=404, detail="Recurso não encontrado")
        arquivo = _arquivo_dentro(pasta, caminho)
        if arquivo is not None:
            cache = CACHE_ASSETS if caminho.startswith("assets/") else CACHE_INDEX
            return FileResponse(arquivo, headers={"Cache-Control": cache})
        return FileResponse(index, headers={"Cache-Control": CACHE_INDEX})

    return True
