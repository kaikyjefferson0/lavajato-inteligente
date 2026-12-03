"""Configurações da aplicação, lidas das variáveis de ambiente (e do .env, se existir).

Ordem de prioridade (do pydantic-settings): variável de ambiente > backend/.env > .env da raiz.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ (pasta do pyproject.toml). Caminhos relativos do .env partem daqui.
PASTA_BACKEND = Path(__file__).resolve().parents[2]
RAIZ_REPOSITORIO = PASTA_BACKEND.parent


URL_SITE_LOCAL = "http://localhost:5173"
HOSTS_LOCAIS = {"localhost", "127.0.0.1", "0.0.0.0", "::1"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(RAIZ_REPOSITORIO / ".env", PASTA_BACKEND / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    AMBIENTE: Literal["desenvolvimento", "teste", "producao"] = "desenvolvimento"

    # Fuso usado para EXIBIR datas e para definir "o dia de hoje". Tudo é gravado em ISO UTC.
    TIMEZONE: str = "America/Recife"

    # --- Banco (PostgreSQL) -------------------------------------------------------------
    # Padrão: o Postgres do docker compose (credencial só de desenvolvimento). Em produção, a
    # URL do Neon pelo endpoint DIRETO (sem -pooler) e com sslmode=require ou verify-full.
    DATABASE_URL: SecretStr = SecretStr("postgresql://lavajato:lavajato@127.0.0.1:5432/lavajato")
    # Pool pequeno: 1 worker. Ociosa recicla antes dos 5 min em que o Neon suspende.
    BANCO_POOL_MIN: int = 1
    BANCO_POOL_MAX: int = 5
    BANCO_POOL_MAX_OCIOSA: float = 240.0  # segundos
    BANCO_POOL_TIMEOUT: float = 15.0  # espera por uma conexão livre (e o Neon "acordar")
    BANCO_TIMEOUT_CONEXAO: int = 10  # segundos para abrir uma conexão

    # --- Autenticação -------------------------------------------------------------------
    # Admin (dono) criado uma única vez na subida, se ainda não existir nenhum admin.
    ADMIN_EMAIL: str | None = None
    ADMIN_SENHA: SecretStr | None = None
    SESSAO_HORAS: int = 12
    # Vazio = segue o ambiente (Secure só em produção).
    COOKIE_SEGURO: bool | None = None
    # Quantos proxies acrescentam ao X-Forwarded-For na frente da API (app/core/rede.py).
    # 0 = sem proxy: vale o IP da conexão. Render: 2 (Cloudflare e o proxy do Render).
    PROXIES_CONFIAVEIS: int = Field(default=0, ge=0, le=5)

    # --- WhatsApp Cloud API (seção 12; guia em docs/WHATSAPP.md) -------------------------
    # false (padrão) = modo console: os avisos só vão para o log e o operador envia pelo wa.me.
    # true = envio real pela Cloud API; exige as quatro credenciais abaixo e URL_SITE.
    WHATSAPP_ATIVO: bool = False
    WHATSAPP_TOKEN: SecretStr | None = None  # token de acesso (nunca vai para o log)
    WHATSAPP_PHONE_NUMBER_ID: str | None = None
    WHATSAPP_SEGREDO_APP: SecretStr | None = None  # App Secret: assina os webhooks
    WHATSAPP_TOKEN_VERIFICACAO: SecretStr | None = None  # desafio do GET do webhook
    WHATSAPP_VERSAO_API: str = "v25.0"
    WHATSAPP_IDIOMA: str = "pt_BR"

    # Endereço público do site: a página de acompanhamento é {URL_SITE}/acompanhar/{token}.
    # Vazio = RENDER_EXTERNAL_URL (o Render define sozinho) ou, fora de produção, o Vite local.
    # Em produção precisa ser https e não pode ser localhost (a API não sobe).
    URL_SITE: str = ""
    RENDER_EXTERNAL_URL: str = ""

    # --- Demonstração (app/modulos/demo) ------------------------------------------------
    # true = a instância publicada é a demonstração: o login mostra as contas públicas e a
    # senha, e ficam bloqueadas as ações que travariam a demo até o reinício diário.
    DEMO: bool = False
    # Senha das três contas públicas (admin, operador e cliente @demo.invalid). Obrigatória com
    # DEMO=true; é mostrada na tela de login. Gerada pelo dono, nunca escrita no código.
    SENHA_DEMO_PUBLICA: SecretStr | None = None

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

    @field_validator(
        "WHATSAPP_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_SEGREDO_APP",
        "WHATSAPP_TOKEN_VERIFICACAO",
        "SENHA_DEMO_PUBLICA",
        mode="before",
    )
    @classmethod
    def _credencial_vazia_e_none(cls, valor: object) -> object:
        if isinstance(valor, str) and not valor.strip():
            return None
        return valor

    @field_validator("URL_SITE", "RENDER_EXTERNAL_URL", mode="after")
    @classmethod
    def _sem_barra_no_fim(cls, valor: str) -> str:
        return valor.strip().rstrip("/")

    @model_validator(mode="after")
    def _url_do_site(self) -> Settings:
        """Preenche a URL_SITE vazia e, em produção, recusa http e endereço local: os links de
        acompanhamento iriam para o celular do cliente apontando para lugar nenhum."""
        if not self.URL_SITE:
            self.URL_SITE = self.RENDER_EXTERNAL_URL or (
                "" if self.AMBIENTE == "producao" else URL_SITE_LOCAL
            )
        if self.AMBIENTE != "producao":
            return self
        partes = urlsplit(self.URL_SITE)
        if partes.scheme != "https" or not partes.hostname:
            raise ValueError(
                "AMBIENTE=producao exige URL_SITE com https:// (ex.: https://<servico>.onrender.com)"
            )
        if partes.hostname in HOSTS_LOCAIS or partes.hostname.endswith(".localhost"):
            raise ValueError("AMBIENTE=producao não aceita URL_SITE local: " + partes.hostname)
        return self

    @model_validator(mode="after")
    def _whatsapp_completo(self) -> Settings:
        """Com o envio real ligado, falta de credencial derruba a subida com o nome de cada uma."""
        if not self.WHATSAPP_ATIVO:
            return self
        faltando = [
            nome
            for nome in (
                "WHATSAPP_TOKEN",
                "WHATSAPP_PHONE_NUMBER_ID",
                "WHATSAPP_SEGREDO_APP",
                "WHATSAPP_TOKEN_VERIFICACAO",
                "URL_SITE",
            )
            if not getattr(self, nome)
        ]
        if faltando:
            raise ValueError(
                "WHATSAPP_ATIVO=true, mas falta configurar: "
                + ", ".join(faltando)
                + " (veja docs/WHATSAPP.md ou deixe WHATSAPP_ATIVO=false para o modo console)"
            )
        return self

    @model_validator(mode="after")
    def _demo_com_senha(self) -> Settings:
        """DEMO=true sem senha (ou com senha fraca) derruba a subida: o login mostraria contas
        que ninguém consegue usar."""
        if not self.DEMO:
            return self
        if self.SENHA_DEMO_PUBLICA is None:
            raise ValueError("DEMO=true exige SENHA_DEMO_PUBLICA")
        from app.modulos.usuarios.regras import validar_senha  # regras puras, sem o app

        try:
            validar_senha(self.SENHA_DEMO_PUBLICA.get_secret_value())
        except ValueError as erro:
            raise ValueError(f"SENHA_DEMO_PUBLICA inválida: {erro}") from None
        return self

    @model_validator(mode="after")
    def _banco_seguro_em_producao(self) -> Settings:
        """Em produção, a conexão com o banco tem que exigir SSL."""
        if self.AMBIENTE != "producao":
            return self
        sslmode = parse_qs(urlsplit(self.url_banco).query).get("sslmode", [""])[-1]
        if sslmode not in ("require", "verify-full"):
            raise ValueError(
                "AMBIENTE=producao exige DATABASE_URL com sslmode=require ou sslmode=verify-full"
            )
        return self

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
    def url_banco(self) -> str:
        return self.DATABASE_URL.get_secret_value()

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
    def whatsapp_modo(self) -> Literal["cloud_api", "console"]:
        return "cloud_api" if self.WHATSAPP_ATIVO else "console"

    def url_acompanhamento(self, token: str) -> str:
        return f"{self.URL_SITE}/acompanhar/{token}"

    @property
    def pasta_frontend(self) -> Path:
        if self.FRONTEND_DIST is not None:
            return self.FRONTEND_DIST
        return RAIZ_REPOSITORIO / "frontend" / "dist"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
