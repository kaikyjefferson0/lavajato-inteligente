"""Outbox das notificações (seção 12): a linha nasce NA MESMA transação da mudança de status.

Quem chama já está dentro da transação de iniciar, concluir ou entregar: se a mudança de status
falhar, a notificação some junto (rollback). O envio acontece depois do commit (`envio.py`).

- Aviso desligado pelo admin (`whatsapp_avisos`): nenhuma linha.
- Sem consentimento, sem celular ou celular que não é brasileiro: linha `ignorada`, com o motivo.
- Desfazer a ação antes do envio: a linha `pendente` vira `ignorada` ("ação desfeita"). O que já
  foi enviado não tem como ser recolhido.
"""

from datetime import datetime
from typing import Any

from psycopg.types.json import Jsonb

from app.core.banco import Conexao
from app.modulos.autenticacao.repositorio import iso
from app.modulos.configuracoes.repositorio import ler_configuracoes, ler_pix
from app.modulos.mensagens.servico import formatar_data_hora, texto_da_hora
from app.modulos.notificacoes import templates
from app.modulos.notificacoes.telefone import para_whatsapp
from app.modulos.notificacoes.templates import TipoDeAviso

STATUS = ("pendente", "registrada", "enviada", "entregue", "lida", "falhou", "ignorada")

MOTIVOS_IGNORADA: dict[str, str] = {
    "sem_consentimento": "O cliente não autorizou avisos pelo WhatsApp",
    "sem_celular": "O cliente não tem celular cadastrado",
    "celular_invalido": "O celular não é um celular brasileiro válido",
    "acao_desfeita": "A ação foi desfeita antes do envio",
}


def _parametros(tipo: TipoDeAviso, conexao: Conexao, atendimento: Any) -> dict[str, Any]:
    if tipo == "iniciou":
        return templates.parametros(tipo, atendimento, pix=ler_pix(conexao))
    if tipo == "concluiu":
        return templates.parametros(
            tipo, atendimento, hora=texto_da_hora(atendimento["concluido_em"])
        )
    return templates.parametros(
        tipo,
        atendimento,
        data_entrada=formatar_data_hora(atendimento["chegada_em"]),
        data_saida=formatar_data_hora(atendimento["entregue_em"]),
    )


def registrar(conexao: Conexao, atendimento: Any, tipo: TipoDeAviso, agora: datetime) -> int | None:
    """Grava o aviso `tipo` do atendimento (já atualizado). Devolve o id se ficou `pendente`
    (quem chama agenda o envio depois do commit); None se não há nada a enviar."""
    if tipo not in ler_configuracoes(conexao).whatsapp_avisos:
        return None
    telefone = para_whatsapp(atendimento["celular"])
    motivo: str | None = None
    if not atendimento["whatsapp_consentimento"]:
        motivo = "sem_consentimento"
    elif not atendimento["celular"]:
        motivo = "sem_celular"
    elif telefone is None:
        motivo = "celular_invalido"
    linha = conexao.execute(
        "INSERT INTO notificacoes (atendimento_id, tipo, telefone, template, parametros, status, "
        "erro_codigo, erro, criado_em, atualizado_em) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (
            atendimento["id"],
            tipo,
            telefone,
            templates.TEMPLATES[tipo],
            Jsonb(_parametros(tipo, conexao, atendimento)),
            "ignorada" if motivo else "pendente",
            motivo,
            MOTIVOS_IGNORADA[motivo] if motivo else None,
            iso(agora),
            iso(agora),
        ),
    ).fetchone()
    return None if motivo else int(linha["id"])


def ignorar_pendentes(
    conexao: Conexao, atendimento_id: int, tipo: TipoDeAviso, agora: datetime
) -> None:
    """O operador desfez a ação: o aviso que ainda não saiu não sai mais."""
    conexao.execute(
        "UPDATE notificacoes SET status = 'ignorada', erro_codigo = 'acao_desfeita', erro = %s, "
        "atualizado_em = %s WHERE atendimento_id = %s AND tipo = %s AND status = 'pendente'",
        (MOTIVOS_IGNORADA["acao_desfeita"], iso(agora), atendimento_id, tipo),
    )


def resumo_para_a_equipe(conexao: Conexao, atendimento_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Para cada atendimento: o status da última notificação e o texto da última mensagem de
    andamento (iniciou/concluiu) ainda visível, que o botão "Enviar pelo WhatsApp" usa no wa.me."""
    if not atendimento_ids:
        return {}
    marcadores = ", ".join(["%s"] * len(atendimento_ids))
    resumo: dict[int, dict[str, Any]] = {
        i: {"tipo": None, "status": None, "erro": None, "motivo": None, "texto": None}
        for i in atendimento_ids
    }
    for linha in conexao.execute(
        f"SELECT n.* FROM notificacoes n WHERE n.atendimento_id IN ({marcadores}) "
        "AND n.id = (SELECT MAX(id) FROM notificacoes m WHERE m.atendimento_id = n.atendimento_id)",
        tuple(atendimento_ids),
    ).fetchall():
        resumo[linha["atendimento_id"]].update(
            tipo=linha["tipo"],
            status=linha["status"],
            erro=linha["erro"],
            motivo=linha["erro_codigo"],
        )
    for linha in conexao.execute(
        f"SELECT b.atendimento_id, b.tipo, b.texto FROM mensagens_bot b "
        f"WHERE b.atendimento_id IN ({marcadores}) AND b.id = (SELECT MAX(id) FROM mensagens_bot c "
        "WHERE c.atendimento_id = b.atendimento_id AND c.tipo IN ('iniciou','concluiu') "
        "AND c.retirada_em IS NULL)",
        tuple(atendimento_ids),
    ).fetchall():
        item = resumo[linha["atendimento_id"]]
        item["texto"] = linha["texto"]
        item["tipo"] = item["tipo"] or linha["tipo"]
    return resumo
