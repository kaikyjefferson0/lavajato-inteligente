"""Webhook de status do WhatsApp (seção 12). Rota pública: a proteção é a assinatura da Meta.

- GET: verificação da Meta (`hub.mode=subscribe`, `hub.verify_token`, `hub.challenge`).
- POST: confere `X-Hub-Signature-256` (HMAC-SHA256 do corpo BRUTO com o App Secret, comparação
  em tempo constante); assinatura ausente ou errada → 401. Atualiza a notificação pelo wamid
  (sent → enviada, delivered → entregue, read → lida, failed → falhou). Idempotente: o status
  nunca volta para trás (um "delivered" atrasado não desfaz o "read"). Guarda o wa_id do
  destinatário (`recipient_id`) para os próximos envios. Responde 200 logo: a Meta reenvia
  o que não receber 200.
"""

import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime
from typing import Annotated, Any

import anyio
from fastapi import APIRouter, Query, Request
from fastapi.responses import PlainTextResponse

from app.core.banco import abrir_conexao, transacao
from app.core.config import settings
from app.core.erros import ErroApp
from app.modulos.autenticacao.repositorio import iso
from app.modulos.notificacoes.envio import guardar_wa_id
from app.modulos.notificacoes.provedores import (
    CONTA_BLOQUEADA,
    MENSAGEM_CONTA_BLOQUEADA,
    ProvedorCloudApi,
)
from app.modulos.tempo_real.dependencias import HubDep

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks/whatsapp", tags=["webhooks"])

_STATUS_DA_META: dict[str, str] = {
    "sent": "enviada",
    "delivered": "entregue",
    "read": "lida",
    "failed": "falhou",
}
# Ordem do avanço: só sobe. `falhou` entra a partir de pendente ou enviada.
_ORDEM: dict[str, int] = {"pendente": 0, "registrada": 0, "enviada": 1, "entregue": 2, "lida": 3}

_NAO_AUTORIZADO = ErroApp(401, "assinatura_invalida", "Assinatura inválida")


def assinatura_confere(corpo: bytes, cabecalho: str | None) -> bool:
    segredo = settings.WHATSAPP_SEGREDO_APP
    if segredo is None or not cabecalho or not cabecalho.startswith("sha256="):
        return False
    esperado = hmac.new(segredo.get_secret_value().encode(), corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, cabecalho.removeprefix("sha256="))


@router.get(
    "",
    response_class=PlainTextResponse,
    summary="Verificação do webhook pela Meta",
    responses={403: {"description": "Token de verificação errado"}},
)
def verificar(
    modo: Annotated[str | None, Query(alias="hub.mode")] = None,
    token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    desafio: Annotated[str | None, Query(alias="hub.challenge")] = None,
) -> PlainTextResponse:
    esperado = settings.WHATSAPP_TOKEN_VERIFICACAO
    if (
        modo != "subscribe"
        or esperado is None
        or token is None
        or desafio is None
        or not hmac.compare_digest(esperado.get_secret_value().encode(), token.encode())
    ):
        raise ErroApp(403, "sem_permissao", "Token de verificação inválido")
    return PlainTextResponse(desafio)


def _erro_do_status(status: dict[str, Any]) -> tuple[str | None, str | None]:
    erros = status.get("errors") or []
    if not erros or not isinstance(erros[0], dict):
        return None, None
    codigo = erros[0].get("code")
    if codigo == CONTA_BLOQUEADA:
        ProvedorCloudApi.avisar_conta_bloqueada()
        return str(CONTA_BLOQUEADA), MENSAGEM_CONTA_BLOQUEADA
    detalhe = (erros[0].get("error_data") or {}).get("details")
    texto = detalhe or erros[0].get("message") or erros[0].get("title") or "Falha na entrega"
    return (str(codigo) if codigo is not None else None), texto


def aplicar_status(statuses: list[dict[str, Any]]) -> int:
    """Aplica os status recebidos. Devolve quantas notificações mudaram."""
    agora = datetime.now(UTC).replace(microsecond=0)
    mudaram = 0
    conexao = abrir_conexao()
    try:
        with transacao(conexao):
            for status in statuses:
                wamid = status.get("id")
                novo = _STATUS_DA_META.get(status.get("status", ""))
                if not wamid or novo is None:
                    continue
                linha = conexao.execute(
                    "SELECT id, status, telefone FROM notificacoes WHERE wamid = ?", (wamid,)
                ).fetchone()
                if linha is None:
                    continue  # mensagem que não é deste sistema (ou já apagada): ignora
                wa_id = status.get("recipient_id")
                if wa_id and linha["telefone"]:
                    guardar_wa_id(conexao, linha["telefone"], str(wa_id), agora)
                atual = linha["status"]
                if novo == "falhou":
                    if atual not in ("pendente", "registrada", "enviada"):
                        continue
                    codigo, texto = _erro_do_status(status)
                    conexao.execute(
                        "UPDATE notificacoes SET status = 'falhou', erro_codigo = ?, erro = ?, "
                        "atualizado_em = ? WHERE id = ?",
                        (codigo, texto, iso(agora), linha["id"]),
                    )
                elif atual in _ORDEM and _ORDEM[novo] > _ORDEM[atual]:
                    conexao.execute(
                        "UPDATE notificacoes SET status = ?, atualizado_em = ? WHERE id = ?",
                        (novo, iso(agora), linha["id"]),
                    )
                else:
                    continue
                mudaram += 1
    finally:
        conexao.close()
    return mudaram


def _statuses(dados: Any) -> list[dict[str, Any]]:
    if not isinstance(dados, dict):
        return []
    encontrados: list[dict[str, Any]] = []
    for entrada in dados.get("entry") or []:
        for mudanca in (entrada or {}).get("changes") or []:
            valor = (mudanca or {}).get("value") or {}
            encontrados.extend(s for s in valor.get("statuses") or [] if isinstance(s, dict))
    return encontrados


@router.post(
    "",
    summary="Status das mensagens enviadas (Meta)",
    responses={401: {"description": "Assinatura ausente ou inválida"}},
)
async def receber(request: Request, hub: HubDep) -> dict[str, bool]:
    corpo = await request.body()
    if not assinatura_confere(corpo, request.headers.get("x-hub-signature-256")):
        raise _NAO_AUTORIZADO
    try:
        dados = json.loads(corpo)
    except ValueError:
        return {"ok": True}  # assinado, mas não é JSON: nada a fazer (e a Meta não reenvia)
    statuses = _statuses(dados)
    if statuses and await anyio.to_thread.run_sync(aplicar_status, statuses):
        hub.publicar_fila(datetime.now(UTC).replace(microsecond=0))
    return {"ok": True}
