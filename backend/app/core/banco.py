"""Conexão com o PostgreSQL (psycopg 3, síncrono) e o pool de conexões.

- Desenvolvimento: o Postgres do docker compose. Testes: um banco criado por execução
  (tests/conftest.py). Produção: o Neon, pelo endpoint direto (sem `-pooler`) e com SSL.
- O pool (`psycopg_pool.ConnectionPool`) é aberto no lifespan da API e fechado ao desligar.
  Sem pool aberto (scripts, testes de unidade), `abrir_conexao` abre uma conexão avulsa.
- As conexões usam autocommit: cada comando fora de transação é confirmado na hora, e as
  escritas que precisam andar juntas usam `transacao()` ou `transacao_imediata()`.
- Linhas como dict (`linha["coluna"]`). Placeholders `%s`.
- Sessão em UTC. Datas (`TIMESTAMPTZ`) chegam ao Python como o MESMO texto de antes,
  `2027-03-10T12:00:00+00:00` (UTC, sem microssegundos), e `DATE` como `2027-03-10`: a API e as
  regras não mudam. Na escrita, o Postgres converte o texto ISO com fuso para `TIMESTAMPTZ`.

Este módulo NUNCA cria tabelas: isso é feito na subida por `migracoes.executar_migracoes`.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC
from typing import Any

import psycopg
from psycopg.adapt import AdaptersMap
from psycopg.rows import DictRow, dict_row
from psycopg.types.datetime import DateLoader, TimestamptzLoader
from psycopg_pool import ConnectionPool

from app.core.config import settings

logger = logging.getLogger(__name__)

type Conexao = psycopg.Connection[DictRow]

# Ordem alfabética de nomes em português ("Álvaro, Bruno, érica, Zé"), igual no Docker e no Neon:
# a collation padrão do banco (C.UTF-8) ordena por código, com acentos e minúsculas no fim.
ORDEM_POR_NOME = 'nome COLLATE "pt-BR-x-icu"'

# Chave do advisory lock das transações de escrita que dependem de uma leitura (vagas, P2).
# Um número fixo qualquer, único no banco; o das migrações é outro (`migracoes.py`).
CHAVE_TRAVA_ESCRITA = 7_301_001


class _DataHoraComoTexto(TimestamptzLoader):
    """`TIMESTAMPTZ` → "2027-03-10T12:00:00+00:00", o formato gravado e devolvido pela API."""

    def load(self, data: Any) -> str:
        return super().load(data).astimezone(UTC).isoformat(timespec="seconds")


class _DataComoTexto(DateLoader):
    """`DATE` → "2027-03-10"."""

    def load(self, data: Any) -> str:
        return super().load(data).isoformat()


ADAPTADORES = AdaptersMap(psycopg.adapters)
ADAPTADORES.register_loader("timestamptz", _DataHoraComoTexto)
ADAPTADORES.register_loader("date", _DataComoTexto)


def parametros_de_conexao() -> dict[str, Any]:
    """O que toda conexão do app usa, avulsa ou do pool."""
    return {
        "autocommit": True,
        "row_factory": dict_row,
        "context": ADAPTADORES,
        "connect_timeout": settings.BANCO_TIMEOUT_CONEXAO,
        # Sessão em UTC: o texto das datas não depende do fuso do servidor.
        "options": "-c TimeZone=UTC",
        "application_name": "lavajato-api",
    }


def conectar(url: str | None = None) -> Conexao:
    """Conexão avulsa (sem pool). Quem abre fecha: use `with conectar() as conexao:`."""
    return psycopg.connect(url or settings.url_banco, **parametros_de_conexao())


# --- Pool ----------------------------------------------------------------------------------

_pool: ConnectionPool[Conexao] | None = None


def abrir_pool() -> ConnectionPool[Conexao]:
    """Abre o pool (chamado no lifespan). Espera a primeira conexão: banco fora do ar
    aparece na subida, não na primeira requisição."""
    global _pool
    pool: ConnectionPool[Conexao] = ConnectionPool(
        settings.url_banco,
        kwargs=parametros_de_conexao(),
        min_size=settings.BANCO_POOL_MIN,
        max_size=settings.BANCO_POOL_MAX,
        # O Neon derruba as conexões ao suspender (5 min parado): testa antes de entregar e
        # recicla as ociosas antes disso.
        check=ConnectionPool.check_connection,
        max_idle=settings.BANCO_POOL_MAX_OCIOSA,
        timeout=settings.BANCO_POOL_TIMEOUT,
        name="lavajato",
        open=False,
    )
    pool.open(wait=True, timeout=settings.BANCO_POOL_TIMEOUT)
    _pool = pool
    return pool


def fechar_pool(pool: ConnectionPool[Conexao]) -> None:
    global _pool
    pool.close()
    if _pool is pool:
        _pool = None


@contextmanager
def abrir_conexao() -> Iterator[Conexao]:
    """Uma conexão do pool (ou avulsa, sem pool), devolvida/fechada no fim do bloco."""
    pool = _pool
    if pool is not None:
        with pool.connection() as conexao:
            yield conexao
        return
    with conectar() as conexao:
        yield conexao


# --- Transações ----------------------------------------------------------------------------


@contextmanager
def transacao(conexao: Conexao) -> Iterator[None]:
    """Transação comum: commit se o bloco terminar bem, rollback se falhar."""
    with conexao.transaction():
        yield


@contextmanager
def transacao_imediata(conexao: Conexao) -> Iterator[None]:
    """Transação de escrita serializada por um advisory lock global.

    Use quando uma leitura decide a escrita (ex.: "ocupados < vagas" antes do INSERT): no
    READ COMMITTED, duas requisições leriam a mesma contagem e as duas gravariam. Com a trava,
    a segunda espera a primeira terminar e já enxerga o que ela gravou (como o BEGIN IMMEDIATE
    do SQLite fazia). A trava sai sozinha no commit ou no rollback (inclusive em ErroApp).
    """
    with conexao.transaction():
        conexao.execute("SELECT pg_advisory_xact_lock(%s)", (CHAVE_TRAVA_ESCRITA,))
        yield


def get_conexao() -> Iterator[Conexao]:
    """Dependência do FastAPI: uma conexão por requisição, devolvida ao pool no final."""
    with abrir_conexao() as conexao:
        yield conexao
