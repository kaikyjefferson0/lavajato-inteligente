"""Configurações da aplicação, lidas das variáveis de ambiente (e do .env, se existir).

Ordem de prioridade (do pydantic-settings): variável de ambiente > backend/.env > .env da raiz.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ (pasta do pyproject.toml). Caminhos relativos do .env partem daqui.
PASTA_BACKEND = Path(__file__).resolve().parents[2]
RAIZ_REPOSITORIO = PASTA_BACKEND.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(RAIZ_REPOSITORIO / ".env", PASTA_BACKEND / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    AMBIENTE: Literal["desenvolvimento", "teste", "producao"] = "desenvolvimento"

    # Fuso usado para EXIBIR datas e para definir "o dia de hoje". Tudo é gravado em ISO UTC.
    TIMEZONE: str = "America/Recife"

    # --- Banco -------------------------------------------------------------------------
    # SQLite local. Caminho relativo é resolvido a partir de backend/.
    SQLITE_PATH: Path = Path("data/lavajato.db")
    # Turso (produção). Com as DUAS preenchidas, a API usa o Turso no lugar do SQLITE_PATH.
    TURSO_DATABASE_URL: str | None = None
    TURSO_AUTH_TOKEN: SecretStr | None = None

    # --- Autenticação -------------------------------------------------------------------
    # Admin (dono) criado uma única vez na subida, se ainda não existir nenhum admin.
    ADMIN_EMAIL: str | None = None
    ADMIN_SENHA: SecretStr | None = None
    SESSAO_HORAS: int = 12
    # Vazio = segue o ambiente (Secure só em produção).
    COOKIE_SEGURO: bool | None = None

    # --- WhatsApp Cloud API (usadas a partir do PR "notificação por WhatsApp") --------
    WHATSAPP_ATIVO: bool = False
    WHATSAPP_TOKEN: SecretStr | None = None
    WHATSAPP_PHONE_NUMBER_ID: str | None = None

    # --- Mensagens do bot (seção 13) ---------------------------------------------------
    # Vazio = ../config/mensagens-bot.json (no Docker: /app/config/mensagens-bot.json).
    MENSAGENS_BOT: Path | None = None

    # --- Front compilado ----------------------------------------------------------------
    # Pasta do build do React. Vazio = ../frontend/dist (no Docker: /app/static).
    FRONTEND_DIST: Path | None = None

    @field_validator("COOKIE_SEGURO", "FRONTEND_DIST", "MENSAGENS_BOT", mode="before")
    @classmethod
    def _vazio_e_none(cls, valor: object) -> object:
        """`COOKIE_SEGURO=`, `FRONTEND_DIST=` e `MENSAGENS_BOT=` vazios = usar o padrão."""
        if isinstance(valor, str) and not valor.strip():
            return None
        return valor

    @field_validator("SQLITE_PATH", mode="after")
    @classmethod
    def _resolver_sqlite(cls, valor: Path) -> Path:
        return valor if valor.is_absolute() else PASTA_BACKEND / valor

    @field_validator("TIMEZONE", mode="after")
    @classmethod
    def _validar_fuso(cls, valor: str) -> str:
        try:
            ZoneInfo(valor)
        except ZoneInfoNotFoundError, ValueError:
            raise ValueError(f"Fuso horário inválido: {valor!r}") from None
        return valor

    @property
    def fuso(self) -> ZoneInfo:
        return ZoneInfo(self.TIMEZONE)

    @property
    def usa_turso(self) -> bool:
        return bool(self.TURSO_DATABASE_URL) and bool(
            self.TURSO_AUTH_TOKEN and self.TURSO_AUTH_TOKEN.get_secret_value()
        )

    @property
    def cookie_seguro(self) -> bool:
        if self.COOKIE_SEGURO is not None:
            return self.COOKIE_SEGURO
        return self.AMBIENTE == "producao"

    @property
    def arquivo_mensagens_bot(self) -> Path:
        if self.MENSAGENS_BOT is not None:
            return self.MENSAGENS_BOT
        return RAIZ_REPOSITORIO / "config" / "mensagens-bot.json"

    @property
    def pasta_frontend(self) -> Path:
        if self.FRONTEND_DIST is not None:
            return self.FRONTEND_DIST
        return RAIZ_REPOSITORIO / "frontend" / "dist"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
