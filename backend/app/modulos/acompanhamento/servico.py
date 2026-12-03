"""Token e visão pública do acompanhamento.

O token nasce no check-in (e no cadastro do balcão) com `secrets.token_urlsafe(16)`: 128 bits,
22 caracteres. A visão pública leva SÓ o necessário para o cliente acompanhar o carro: primeiro
nome, veículo, tipo de lavagem, status, posição, previsão e os horários. Nunca telefone, e-mail,
valores, forma de pagamento nem dado de outro cliente.

O link vale até 24 h depois do fim do atendimento (entrega, cancelamento ou não comparecimento);
depois disso, e para qualquer token desconhecido, a resposta é o mesmo 404.
"""

import math
import re
import secrets
from datetime import datetime, timedelta
from typing import Any

from app.core.banco import Conexao
from app.modulos.autenticacao.repositorio import iso
from app.modulos.fila.servico import EstadoDaFila
from app.modulos.notificacoes.templates import primeiro_nome, veiculo

BYTES_DO_TOKEN = 16
VALIDADE_DEPOIS_DO_FIM = timedelta(hours=24)
_FORMATO = re.compile(r"[A-Za-z0-9_-]{22,128}")
_FIM: dict[str, str] = {
    "entregue": "entregue_em",
    "cancelado": "cancelado_em",
    "nao_compareceu": "nao_compareceu_em",
}


def gerar_token() -> str:
    return secrets.token_urlsafe(BYTES_DO_TOKEN)


def valido(linha: Any, agora: datetime) -> bool:
    coluna = _FIM.get(linha["status"])
    if coluna is None or linha[coluna] is None:
        return True
    return agora - datetime.fromisoformat(linha[coluna]) <= VALIDADE_DEPOIS_DO_FIM


def buscar(conexao: Conexao, token: str, agora: datetime) -> Any:
    """O atendimento do token, ou None (formato errado, desconhecido ou expirado)."""
    if not _FORMATO.fullmatch(token):
        return None
    linha = conexao.execute(
        "SELECT * FROM atendimentos WHERE token_acompanhamento = %s", (token,)
    ).fetchone()
    return linha if linha is not None and valido(linha, agora) else None


def visao(linha: Any, estado: EstadoDaFila) -> dict[str, Any]:
    status = linha["status"]
    posicao = (
        next((p.posicao for p in estado.ordem if p.item.id == linha["id"]), None)
        if status == "aguardando"
        else None
    )
    previsao_ativa = estado.configuracoes.previsao_ativa
    previsao = (
        estado.previsto.get(linha["id"])
        if previsao_ativa and status in ("aguardando", "em_lavagem")
        else None
    )
    previsto = previsao.previsto if previsao is not None else None
    return {
        "primeiro_nome": primeiro_nome(linha["nome_cliente"]),
        "veiculo": veiculo(linha["modelo"], linha["placa"]),
        "tipo_lavagem": linha["servico_nome"],
        "status": status,
        "posicao": posicao,
        "previsao_ativa": previsao_ativa,
        "previsto": iso(previsto) if previsto else None,
        "minutos_restantes": (
            max(0, math.ceil((previsto - estado.agora).total_seconds() / 60)) if previsto else None
        ),
        "atrasado": previsao.atrasado if previsao is not None else None,
        "chegada_em": linha["chegada_em"],
        "iniciado_em": linha["iniciado_em"],
        "concluido_em": linha["concluido_em"],
    }
