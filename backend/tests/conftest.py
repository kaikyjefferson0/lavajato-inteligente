"""Configuração comum dos testes: um PostgreSQL de verdade.

- Por execução: o conftest cria o banco `lavajato_teste_<aleatório>` no servidor de
  DATABASE_URL_TESTE (padrão: o Postgres do docker compose), roda as migrações uma vez e o
  apaga no fim (`DROP DATABASE ... WITH (FORCE)`).
- Entre testes: TRUNCATE de todas as tabelas (ids recomeçam do 1) e os dados iniciais de novo.
  Rollback por teste não serve: o app faz os próprios commits e usa várias conexões (pool,
  threads de envio, SSE).
- Trava de segurança: só aceita servidor local (localhost/127.0.0.1/::1). Nunca o Neon.

As variáveis abaixo são definidas ANTES de importar a aplicação, para que nenhum teste
leia o .env do desenvolvedor.
"""

import os

from tests.servidor_de_teste import (
    NOME_BANCO_TESTE,
    URL_BANCO_TESTE,
    URL_SERVIDOR_TESTE,
    url_do_banco,
)

os.environ["AMBIENTE"] = "teste"
os.environ["DATABASE_URL"] = URL_BANCO_TESTE
os.environ["BANCO_POOL_MAX"] = "10"
os.environ["WHATSAPP_ATIVO"] = "false"
os.environ["ADMIN_EMAIL"] = ""
os.environ["ADMIN_SENHA"] = ""
os.environ["COOKIE_SEGURO"] = "false"

import json
import secrets
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import DictRow, dict_row

from app.core.banco import ADAPTADORES
from app.core.config import settings
from app.core.esquema import DADOS_INICIAIS, TABELAS_DE_NEGOCIO
from app.core.migracoes import executar_migracoes
from app.core.relogio import agora
from app.main import criar_app
from app.modulos.usuarios.repositorio import criar_usuario

type Linha = dict[str, Any]

SENHA_PADRAO = "senha123"


def conectar_banco(url: str, *, autocommit: bool = False) -> psycopg.Connection[DictRow]:
    """Conexão direta dos testes, com as mesmas conversões do app (datas como texto ISO).

    Sem autocommit, `with con:` confirma no fim do bloco (rollback se falhar) e fecha.
    """
    return psycopg.connect(
        url,
        autocommit=autocommit,
        row_factory=dict_row,
        context=ADAPTADORES,
        options="-c TimeZone=UTC",
    )


def _servidor() -> psycopg.Connection[DictRow]:
    return conectar_banco(URL_SERVIDOR_TESTE, autocommit=True)


def criar_banco(nome: str) -> str:
    """Cria um banco vazio com o mesmo locale do Neon (provedor builtin, C.UTF-8)."""
    with _servidor() as con:
        con.execute(
            sql.SQL(
                "CREATE DATABASE {} TEMPLATE template0 ENCODING 'UTF8' "
                "LOCALE_PROVIDER builtin BUILTIN_LOCALE 'C.UTF-8' LOCALE 'C.UTF-8'"
            ).format(sql.Identifier(nome))
        )
    return url_do_banco(nome)


def apagar_banco(nome: str) -> None:
    with _servidor() as con:
        con.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(nome)))


@pytest.fixture(scope="session", autouse=True)
def banco_da_execucao() -> Iterator[str]:
    """O banco desta execução do pytest, migrado uma vez e apagado no fim."""
    criar_banco(NOME_BANCO_TESTE)
    try:
        with conectar_banco(URL_BANCO_TESTE, autocommit=True) as con:
            executar_migracoes(con)
        yield URL_BANCO_TESTE
    finally:
        apagar_banco(NOME_BANCO_TESTE)


_TRUNCATE = "TRUNCATE {} RESTART IDENTITY CASCADE".format(", ".join(sorted(TABELAS_DE_NEGOCIO)))


@pytest.fixture(scope="session")
def conexao_dos_testes(banco_da_execucao: str) -> Iterator[psycopg.Connection[DictRow]]:
    """Uma conexão (autocommit) para a limpeza e os ajudantes do conftest durante a execução
    inteira: abrir uma conexão nova custa ~20 ms no Docker Desktop do Windows."""
    with conectar_banco(banco_da_execucao, autocommit=True) as con:
        # Algo preso num teste anterior aparece como erro, não como execução parada.
        con.execute("SET lock_timeout = '10s'")
        yield con


@pytest.fixture(autouse=True)
def banco_temporario(
    conexao_dos_testes: psycopg.Connection[DictRow],
    banco_da_execucao: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> str:
    """Cada teste começa com o banco zerado (só os dados iniciais). Devolve a URL do banco."""
    with conexao_dos_testes.transaction():
        conexao_dos_testes.execute(_TRUNCATE)
        for comando in DADOS_INICIAIS:
            conexao_dos_testes.execute(comando)
    monkeypatch.setattr(settings, "FRONTEND_DIST", tmp_path / "sem-front")
    textos = tmp_path / "mensagens-bot.json"
    textos.write_text(json.dumps(TEXTOS_DE_TESTE, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(settings, "MENSAGENS_BOT", textos)
    return banco_da_execucao


@pytest.fixture
def banco_vazio() -> Iterator[str]:
    """Um banco à parte, sem nenhuma tabela (migrações e esquema do zero). Devolve a URL."""
    nome = f"lavajato_vazio_{secrets.token_hex(4)}"
    url = criar_banco(nome)
    try:
        yield url
    finally:
        apagar_banco(nome)


# Textos do bot dos testes: uma cópia fixa, para os testes não dependerem do que o dono escrever
# em config/mensagens-bot.json (o arquivo real é conferido em test_chatbot.py).
TEXTOS_DE_TESTE = {
    "iniciou": (
        "Olá, {nome}! A lavagem do seu {modelo} ({placa}) foi iniciada e está em andamento. "
        "{previsao}\n{pix}"
    ),
    "concluiu": "Lavagem concluída! Seu {modelo} ({placa}) está pronto. Pode vir buscar o veículo.",
    "entrega": (
        "Olá, {nome}! 🚗✨\nSeu {modelo} ({placa}) está pronto e já foi entregue.\n\n"
        "Lavagem realizada: {tipo_lavagem}\nChegada: {data_entrada}\nEntrega: {data_saida}\n\n"
        "Obrigado pela preferência e volte sempre!"
    ),
}


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    """Cliente HTTP com o lifespan rodando (migrações conferidas e pool aberto)."""
    with TestClient(criar_app()) as http:
        yield http


@pytest.fixture
def novo_usuario(
    banco_temporario: str, conexao_dos_testes: psycopg.Connection[DictRow]
) -> Callable[..., int]:
    """Cria um usuário direto no banco. Devolve o id."""

    def _criar(
        papel: str = "cliente",
        email: str | None = None,
        senha: str = SENHA_PADRAO,
        nome: str = "Pessoa Teste",
    ) -> int:
        with conexao_dos_testes.transaction():
            return criar_usuario(
                conexao_dos_testes,
                nome=nome,
                email=email or f"{papel}@exemplo.com",
                senha=senha,
                papel=papel,
                celular="+5581999999999" if papel == "cliente" else None,
                agora=datetime.now(UTC),
            )

    return _criar


def entrar(http: TestClient, email: str, senha: str = SENHA_PADRAO) -> dict[str, object]:
    resposta = http.post("/api/v1/sessoes", json={"email": email, "senha": senha})
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


# --- Agenda e atendimentos: relógio fixo e configurações ---------------------------------

RECIFE = ZoneInfo("America/Recife")


@dataclass
class Relogio:
    """O "agora" das rotas de negócio nos testes. Nunca o relógio real (evita testes instáveis)."""

    agora: datetime

    def ir_para(self, local: str) -> None:
        """Muda para um horário de Recife, como "2027-03-10 09:00"."""
        self.agora = datetime.fromisoformat(local).replace(tzinfo=RECIFE).astimezone(UTC)

    def avancar(self, minutos: int) -> None:
        self.agora += timedelta(minutes=minutos)


# Quarta-feira, 10/03/2027, 09:00 em Recife (12:00 UTC). Segunda a sábado abertos por padrão.
AGORA_PADRAO = "2027-03-10 09:00"


@pytest.fixture
def relogio(cliente: TestClient) -> Relogio:
    r = Relogio(datetime.now(UTC))
    r.ir_para(AGORA_PADRAO)
    cliente.app.dependency_overrides[agora] = lambda: r.agora  # type: ignore[attr-defined]
    return r


@pytest.fixture
def configurar(
    banco_temporario: str, conexao_dos_testes: psycopg.Connection[DictRow]
) -> Callable[..., None]:
    """Muda configurações direto no banco: configurar(vagas="1", dias_semana="1,2")."""

    def _configurar(**valores: str) -> None:
        with conexao_dos_testes.transaction():
            for chave, valor in valores.items():
                conexao_dos_testes.execute(
                    "UPDATE configuracoes SET valor = %s WHERE chave = %s", (valor, chave)
                )

    return _configurar


@pytest.fixture
def consultar(
    banco_temporario: str, conexao_dos_testes: psycopg.Connection[DictRow]
) -> Callable[..., list[Linha]]:
    """Lê o banco direto (para conferir eventos e consentimento). Placeholders `%s`."""

    def _consultar(consulta: str, *parametros: object) -> list[Linha]:
        return conexao_dos_testes.execute(consulta, parametros or None).fetchall()

    return _consultar
