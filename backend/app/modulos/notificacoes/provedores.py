"""Provedores do envio: console (padrão) e WhatsApp Cloud API (WHATSAPP_ATIVO=true).

Os dois seguem `ProvedorWhatsApp` e devolvem um `Resultado`; quem grava no banco é o envio
(`envio.py`). O token de acesso nunca vai para o log.

Classificação dos erros da Cloud API:
- temporário (nova tentativa): HTTP 429, HTTP 5xx, timeout, falha de rede e os códigos de limite
  de taxa da Meta (130429, 131048, 131056);
- definitivo (falhou na hora): qualquer outro 4xx. O 131031 (conta do WhatsApp Business
  bloqueada, comum enquanto a empresa não é verificada) ganha a mensagem amigável e um aviso no
  log uma vez por processo.
"""

import logging
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx2 as httpx

logger = logging.getLogger(__name__)

type Desfecho = Literal["registrada", "enviada", "temporario", "definitivo"]

CONTA_BLOQUEADA = 131031
MENSAGEM_CONTA_BLOQUEADA = "Conta do WhatsApp Business bloqueada: verifique a empresa na Meta"
_LIMITES_DE_TAXA = frozenset({130429, 131048, 131056})


@dataclass(frozen=True)
class Resultado:
    desfecho: Desfecho
    wamid: str | None = None
    wa_id: str | None = None  # o número como a Meta o identifica (pode vir sem o 9)
    erro_codigo: str | None = None
    erro: str | None = None


class ProvedorWhatsApp(Protocol):
    modo: Literal["console", "cloud_api"]

    async def enviar(self, mensagem: dict[str, Any]) -> Resultado: ...


def _final(numero: str) -> str:
    return f"…{numero[-4:]}" if len(numero) > 4 else numero


class ProvedorConsole:
    """Modo teste: escreve no log o que seria enviado. A notificação fica `registrada` e o
    operador manda pelo botão "Enviar pelo WhatsApp" (wa.me)."""

    modo: Literal["console"] = "console"

    async def enviar(self, mensagem: dict[str, Any]) -> Resultado:
        template = mensagem["template"]
        corpo = next((c["parameters"] for c in template["components"] if c["type"] == "body"), [])
        logger.info(
            "[WhatsApp console] %s para %s: %s",
            template["name"],
            _final(mensagem["to"]),
            " | ".join(p["text"] for p in corpo),
        )
        return Resultado("registrada")


class ProvedorCloudApi:
    """POST https://graph.facebook.com/{versão}/{phone number id}/messages, com timeout."""

    modo: Literal["cloud_api"] = "cloud_api"
    _avisou_conta_bloqueada = False  # por processo: o aviso do 131031 vai ao log uma vez

    def __init__(
        self,
        *,
        token: str,
        phone_number_id: str,
        versao: str,
        timeout: float = 10.0,
        transporte: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._token = token
        self._url = f"https://graph.facebook.com/{versao}/{phone_number_id}/messages"
        self._timeout = timeout
        self._transporte = transporte  # os testes passam um MockTransport

    async def enviar(self, mensagem: dict[str, Any]) -> Resultado:
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._transporte
            ) as cliente:
                resposta = await cliente.post(
                    self._url,
                    json=mensagem,
                    headers={"Authorization": f"Bearer {self._token}"},
                )
        except httpx.TimeoutException:
            return Resultado(
                "temporario", erro_codigo="timeout", erro="A Meta não respondeu a tempo"
            )
        except httpx.TransportError as erro:
            return Resultado(
                "temporario", erro_codigo="rede", erro=f"Falha de rede: {type(erro).__name__}"
            )
        return self._interpretar(resposta)

    def _interpretar(self, resposta: httpx.Response) -> Resultado:
        try:
            corpo = resposta.json()
        except ValueError:
            corpo = {}
        if not isinstance(corpo, dict):
            corpo = {}
        if resposta.is_success:
            mensagens = corpo.get("messages") or [{}]
            contatos = corpo.get("contacts") or [{}]
            return Resultado(
                "enviada", wamid=mensagens[0].get("id"), wa_id=contatos[0].get("wa_id")
            )
        erro = corpo.get("error") if isinstance(corpo.get("error"), dict) else {}
        codigo = erro.get("code")
        if codigo == CONTA_BLOQUEADA:
            self.avisar_conta_bloqueada()
            return Resultado(
                "definitivo", erro_codigo=str(CONTA_BLOQUEADA), erro=MENSAGEM_CONTA_BLOQUEADA
            )
        texto = erro.get("message") or resposta.reason_phrase or "Erro da Meta"
        codigo_texto = str(codigo) if codigo is not None else f"http_{resposta.status_code}"
        temporario = (
            resposta.status_code == 429 or resposta.status_code >= 500 or codigo in _LIMITES_DE_TAXA
        )
        return Resultado(
            "temporario" if temporario else "definitivo", erro_codigo=codigo_texto, erro=texto
        )

    @classmethod
    def avisar_conta_bloqueada(cls) -> None:
        if not cls._avisou_conta_bloqueada:
            cls._avisou_conta_bloqueada = True
            logger.warning(
                "WhatsApp: a Meta respondeu 131031 (conta do WhatsApp Business bloqueada). "
                "Verifique a empresa no Gerenciador de Negócios da Meta; enquanto isso, use "
                "WHATSAPP_ATIVO=false (modo console). Os avisos não serão reenviados."
            )


def criar_provedor() -> ProvedorWhatsApp:
    """Escolhido por WHATSAPP_ATIVO. As credenciais já foram conferidas na subida (config.py)."""
    from app.core.config import settings

    if not settings.WHATSAPP_ATIVO:
        return ProvedorConsole()
    assert settings.WHATSAPP_TOKEN is not None and settings.WHATSAPP_PHONE_NUMBER_ID
    return ProvedorCloudApi(
        token=settings.WHATSAPP_TOKEN.get_secret_value(),
        phone_number_id=settings.WHATSAPP_PHONE_NUMBER_ID,
        versao=settings.WHATSAPP_VERSAO_API,
    )
