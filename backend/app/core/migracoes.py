"""Executor de migrações versionadas, igual no SQLite e no Turso.

Cada migração tem uma versão inteira (1, 2, 3...), um nome e uma lista de comandos SQL.
A tabela `schema_migracoes` guarda as versões aplicadas. Na subida, as pendentes são
aplicadas em ordem, cada uma na sua transação: ou a migração inteira entra, ou nada.

Regras:
- Uma migração aplicada NUNCA é editada. Para mudar o banco, crie a próxima versão.
- Um comando por item da lista (o adaptador do Turso não executa scripts com vários `;`).
- A lista oficial (`MIGRACOES`) e as tabelas de negócio ficam em `app/core/esquema.py`.
"""

import logging
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime

from app.core.banco import Conexao
from app.core.esquema import MIGRACOES, TABELAS_DE_NEGOCIO, Migracao

logger = logging.getLogger(__name__)

SQL_TABELA_CONTROLE = """
CREATE TABLE IF NOT EXISTS schema_migracoes (
    versao INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    aplicada_em TEXT NOT NULL
)
"""


class ErroMigracao(RuntimeError):
    """A lista de migrações é inválida ou o banco está à frente do código."""


def agora_utc_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def validar_lista(migracoes: Sequence[Migracao]) -> None:
    """As versões precisam ser 1, 2, 3... sem buracos nem repetição."""
    esperadas = list(range(1, len(migracoes) + 1))
    encontradas = [m.versao for m in migracoes]
    if encontradas != esperadas:
        raise ErroMigracao(f"Versões fora de ordem: {encontradas} (esperado {esperadas})")
    for migracao in migracoes:
        if not migracao.comandos:
            raise ErroMigracao(f"Migração {migracao.versao} sem comandos")


def versoes_aplicadas(conexao: Conexao) -> set[int]:
    linhas = conexao.execute("SELECT versao FROM schema_migracoes").fetchall()
    return {int(linha["versao"]) for linha in linhas}


def versao_atual(conexao: Conexao) -> int:
    linha = conexao.execute("SELECT COALESCE(MAX(versao), 0) AS v FROM schema_migracoes").fetchone()
    return int(linha["v"]) if linha is not None else 0


def tabelas_faltando(conexao: Conexao) -> list[str]:
    """Tabelas de negócio que deveriam existir e não existem (vazio = esquema completo)."""
    linhas = conexao.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    existentes = {linha["name"] for linha in linhas}
    return sorted(TABELAS_DE_NEGOCIO - existentes)


def executar_migracoes(conexao: Conexao, migracoes: Sequence[Migracao] = MIGRACOES) -> list[int]:
    """Cria a tabela de controle e aplica as migrações pendentes. Devolve as aplicadas agora."""
    validar_lista(migracoes)
    conexao.execute(SQL_TABELA_CONTROLE)
    conexao.commit()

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
            conexao.execute("BEGIN IMMEDIATE")
            for comando in migracao.comandos:
                conexao.execute(comando)
            conexao.execute(
                "INSERT INTO schema_migracoes (versao, nome, aplicada_em) VALUES (?, ?, ?)",
                (migracao.versao, migracao.nome, agora_utc_iso()),
            )
            conexao.commit()
        except sqlite3.Error:
            conexao.rollback()
            logger.exception("Falha na migração %s (%s)", migracao.versao, migracao.nome)
            raise
        logger.info("Migração %s aplicada: %s", migracao.versao, migracao.nome)
        novas.append(migracao.versao)
    return novas
