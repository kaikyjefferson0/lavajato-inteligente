"""O servidor PostgreSQL dos testes e o nome do banco desta execução.

Fica fora do conftest porque é lido ANTES de importar o app (que lê DATABASE_URL na importação).
Não importa nada do app.
"""

import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from dotenv import dotenv_values

_RAIZ = Path(__file__).resolve().parents[2]

# Padrão: o Postgres do docker compose. No CI, a variável vem do workflow.
URL_SERVIDOR_TESTE: str = (
    os.environ.get("DATABASE_URL_TESTE")
    or dotenv_values(_RAIZ / ".env").get("DATABASE_URL_TESTE")
    or "postgresql://lavajato:lavajato@127.0.0.1:5432/lavajato"
)

# Trava de segurança: os testes criam e apagam bancos. Nunca num servidor remoto (Neon).
HOSTS_LOCAIS = frozenset({"localhost", "127.0.0.1", "::1"})
if urlsplit(URL_SERVIDOR_TESTE).hostname not in HOSTS_LOCAIS:
    raise RuntimeError(
        "DATABASE_URL_TESTE precisa apontar para um PostgreSQL local (localhost/127.0.0.1): "
        "os testes criam e apagam bancos nele."
    )


def url_do_banco(nome: str) -> str:
    """A URL do servidor de testes trocando só o nome do banco."""
    return urlunsplit(urlsplit(URL_SERVIDOR_TESTE)._replace(path=f"/{nome}"))


NOME_BANCO_TESTE = f"lavajato_teste_{secrets.token_hex(4)}"
URL_BANCO_TESTE = url_do_banco(NOME_BANCO_TESTE)
