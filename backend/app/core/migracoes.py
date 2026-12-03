"""Executor de migrações versionadas (PostgreSQL).

Cada migração tem uma versão inteira (1, 2, 3...), um nome e uma lista de comandos SQL.
A tabela `schema_migracoes` guarda as versões aplicadas. Na subida, as pendentes são
aplicadas em ordem, cada uma na sua transação: ou a migração inteira entra (DDL incluído), ou
nada. Um advisory lock de sessão impede duas instâncias de migrarem ao mesmo tempo no deploy:
a segunda espera e, quando entra, já encontra tudo aplicado.

Regras:
- Uma migração aplicada NUNCA é editada. Para mudar o banco, crie a próxima versão.
- Um comando por item da lista.
- A lista oficial (`MIGRACOES`) e as tabelas de negócio ficam em `app/core/esquema.py`.
"""

import logging
from collections.abc import Sequence
from contextlib import suppress

import psycopg

from app.core.banco import Conexao
from app.core.esquema import MIGRACOES, TABELAS_DE_NEGOCIO, Migracao

logger = logging.getLogger(__name__)

# Chave do advisory lock das migrações (diferente da trava de escrita do `banco.py`).
CHAVE_TRAVA_MIGRACOES = 7_301_000

SQL_TABELA_CONTROLE = """
CREATE TABLE IF NOT EXISTS schema_migracoes (
    versao INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    aplicada_em TIMESTAMPTZ NOT NULL DEFAULT date_trunc('second', now())
)
"""


class ErroMigracao(RuntimeError):
    """A lista de migrações é inválida ou o banco está à frente do código."""


def validar_lista(migracoes: Sequence[Migracao]) -> None:
    """As versões precisam ser 1, 2, 3... sem buracos nem repetição."""
    esperadas = list(range(1, len(migracoes) + 1))
    encontradas = [m.versao for m in migracoes]
    if encontradas != esperadas:
        raise ErroMigracao(f"Versões fora de ordem: {encontradas} (esperado {esperadas})")
    for migracao in migracoes:
        if not migracao.comandos:
            raise ErroMigracao(f"Migração {migracao.versao} sem comandos")


def _existe_tabela(conexao: Conexao, nome: str) -> bool:
    linha = conexao.execute(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_schema = current_schema() AND table_name = %s",
        (nome,),
    ).fetchone()
    return linha is not None


def versoes_aplicadas(conexao: Conexao) -> set[int]:
    linhas = conexao.execute("SELECT versao FROM schema_migracoes").fetchall()
    return {int(linha["versao"]) for linha in linhas}


def versao_atual(conexao: Conexao) -> int:
    """A maior versão aplicada (0 se o banco ainda não foi migrado)."""
    if not _existe_tabela(conexao, "schema_migracoes"):
        return 0
    linha = conexao.execute("SELECT COALESCE(MAX(versao), 0) AS v FROM schema_migracoes").fetchone()
    return int(linha["v"]) if linha is not None else 0


def tabelas_faltando(conexao: Conexao) -> list[str]:
    """Tabelas de negócio que deveriam existir e não existem (vazio = esquema completo)."""
    linhas = conexao.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = current_schema() AND table_type = 'BASE TABLE'"
    ).fetchall()
    existentes = {linha["table_name"] for linha in linhas}
    return sorted(TABELAS_DE_NEGOCIO - existentes)


def executar_migracoes(conexao: Conexao, migracoes: Sequence[Migracao] = MIGRACOES) -> list[int]:
    """Cria a tabela de controle e aplica as migrações pendentes. Devolve as aplicadas agora.

    A conexão precisa estar em autocommit (como as do `banco.py`).
    """
    validar_lista(migracoes)
    conexao.execute("SELECT pg_advisory_lock(%s)", (CHAVE_TRAVA_MIGRACOES,))
    try:
        conexao.execute(SQL_TABELA_CONTROLE)
        aplicadas = versoes_aplicadas(conexao)
        maior_conhecida = len(migracoes)
        if aplicadas and max(aplicadas) > maior_conhecida:
            raise ErroMigracao(
                f"O banco está na versão {max(aplicadas)}, mas o código só conhece até "
                f"{maior_conhecida}. Atualize o código antes de subir."
            )

        novas: list[int] = []
        for migracao in migracoes:
            if migracao.versao in aplicadas:
                continue
            try:
                with conexao.transaction():
                    for comando in migracao.comandos:
                        conexao.execute(comando)
                    conexao.execute(
                        "INSERT INTO schema_migracoes (versao, nome) VALUES (%s, %s)",
                        (migracao.versao, migracao.nome),
                    )
            except psycopg.Error:
                logger.exception("Falha na migração %s (%s)", migracao.versao, migracao.nome)
                raise
            logger.info("Migração %s aplicada: %s", migracao.versao, migracao.nome)
            novas.append(migracao.versao)
        return novas
    finally:
        # Conexão caída: a trava de sessão já foi solta pelo servidor, e o erro original segue.
        with suppress(psycopg.Error):
            conexao.execute("SELECT pg_advisory_unlock(%s)", (CHAVE_TRAVA_MIGRACOES,))
