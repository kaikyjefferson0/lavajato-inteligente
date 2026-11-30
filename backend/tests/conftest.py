"""Configuração comum dos testes.

As variáveis abaixo são definidas ANTES de importar a aplicação, para que nenhum teste
leia o .env do desenvolvedor nem fale com o Turso de verdade.
"""

import os

os.environ["AMBIENTE"] = "teste"
os.environ["TURSO_DATABASE_URL"] = ""
os.environ["TURSO_AUTH_TOKEN"] = ""
os.environ["WHATSAPP_ATIVO"] = "false"
os.environ["ADMIN_EMAIL"] = ""
os.environ["ADMIN_SENHA"] = ""
os.environ["COOKIE_SEGURO"] = "false"

import json
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.relogio import agora
from app.main import criar_app
from app.modulos.usuarios.repositorio import criar_usuario

SENHA_PADRAO = "senha123"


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


@pytest.fixture(autouse=True)
def banco_temporario(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Cada teste usa o seu próprio arquivo SQLite, criado pelas migrações na subida."""
    caminho = tmp_path / "teste.db"
    monkeypatch.setattr(settings, "SQLITE_PATH", caminho)
    monkeypatch.setattr(settings, "FRONTEND_DIST", tmp_path / "sem-front")
    textos = tmp_path / "mensagens-bot.json"
    textos.write_text(json.dumps(TEXTOS_DE_TESTE, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(settings, "MENSAGENS_BOT", textos)
    return caminho


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    """Cliente HTTP com o lifespan rodando (migrações aplicadas)."""
    with TestClient(criar_app()) as http:
        yield http


@pytest.fixture
def novo_usuario(banco_temporario: Path) -> Callable[..., int]:
    """Cria um usuário direto no banco (o app já precisa ter subido). Devolve o id."""

    def _criar(
        papel: str = "cliente",
        email: str | None = None,
        senha: str = SENHA_PADRAO,
        nome: str = "Pessoa Teste",
    ) -> int:
        con = sqlite3.connect(banco_temporario)
        con.row_factory = sqlite3.Row
        try:
            with con:
                return criar_usuario(
                    con,
                    nome=nome,
                    email=email or f"{papel}@exemplo.com",
                    senha=senha,
                    papel=papel,
                    celular="+5581999999999" if papel == "cliente" else None,
                    agora=datetime.now(UTC),
                )
        finally:
            con.close()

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
def configurar(banco_temporario: Path) -> Callable[..., None]:
    """Muda configurações direto no banco: configurar(vagas="1", dias_semana="1,2")."""

    def _configurar(**valores: str) -> None:
        con = sqlite3.connect(banco_temporario)
        try:
            with con:
                for chave, valor in valores.items():
                    con.execute(
                        "UPDATE configuracoes SET valor = ? WHERE chave = ?", (valor, chave)
                    )
        finally:
            con.close()

    return _configurar


@pytest.fixture
def consultar(banco_temporario: Path) -> Callable[..., list[sqlite3.Row]]:
    """Lê o banco direto (para conferir eventos e consentimento)."""

    def _consultar(sql: str, *parametros: object) -> list[sqlite3.Row]:
        con = sqlite3.connect(banco_temporario)
        con.row_factory = sqlite3.Row
        try:
            return con.execute(sql, parametros).fetchall()
        finally:
            con.close()

    return _consultar
