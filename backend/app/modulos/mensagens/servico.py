"""Mensagens do bot (seção 13): gravação junto com a mudança de status, retirada e leitura.

Quem chama já está dentro da transação da mudança de status: a mensagem entra (ou é retirada) no
mesmo commit. A publicação no SSE fica para depois do commit, com o que estas funções devolvem.
Cliente de balcão (sem conta, D10): a mensagem é gravada com `usuario_id` NULL e não aparece em
nenhum chat.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.core.banco import Conexao
from app.core.config import settings
from app.modulos.atendimentos import repositorio as atendimentos
from app.modulos.autenticacao.repositorio import iso
from app.modulos.configuracoes.pix import Pix, formatar_chave
from app.modulos.configuracoes.repositorio import ler_pix
from app.modulos.mensagens.textos import VARIAVEIS_DA_ENTREGA, TipoDoBot, montar, usa_variavel


def formatar_reais(centavos: int) -> str:
    """4000 → "R$ 40,00"; 123456 → "R$ 1.234,56" (pt-BR, sem depender do locale do sistema)."""
    reais, resto = divmod(abs(centavos), 100)
    inteiro = f"{reais:,}".replace(",", ".")
    return f"{'-' if centavos < 0 else ''}R$ {inteiro},{resto:02d}"


def texto_da_previsao(previsto: datetime | None) -> str:
    """ "Pronto por volta de 14:35." no fuso de Recife; vazio sem previsão."""
    if previsto is None:
        return ""
    return f"Pronto por volta de {previsto.astimezone(settings.fuso):%H:%M}."


def texto_do_pix(pix: Pix | None, valor: str) -> str:
    """A frase do {pix}. Sem chave cadastrada fica vazia (a linha some da mensagem)."""
    if pix is None:
        return ""
    return (
        f"Se quiser adiantar o pagamento: chave PIX {formatar_chave(pix)}, "
        f"em nome de {pix.nome} ({valor})."
    )


def texto_da_hora(iso_utc: str | None) -> str:
    """ "14:35" no fuso de Recife; vazio sem horário."""
    if not iso_utc:
        return ""
    return f"{datetime.fromisoformat(iso_utc).astimezone(settings.fuso):%H:%M}"


def link_de_acompanhamento(atendimento: Any) -> str:
    token = atendimento["token_acompanhamento"]
    return settings.url_acompanhamento(token) if token else ""


@dataclass(frozen=True)
class MensagemNova:
    """O que publicar depois do commit. `usuario_id` None = balcão: não vai para ninguém."""

    usuario_id: int | None
    dados: dict[str, Any]


@dataclass(frozen=True)
class MensagemRetirada:
    """O que publicar depois do commit: a mensagem já no formato de retirada."""

    usuario_id: int | None
    dados: dict[str, Any]


def para_dict(linha: Any) -> dict[str, Any]:
    """A mensagem para o cliente. Retirada (o operador desfez): sem o texto original nem os
    dados do PIX; só `com_pix`, para a tela pedir "se você já fez o PIX, avise no balcão"."""
    base = {
        "id": linha["id"],
        "atendimento_id": linha["atendimento_id"],
        "tipo": linha["tipo"],
        "criado_em": linha["criado_em"],
        "com_pix": bool(linha["pix_chave"]),
    }
    if linha["retirada_em"] is not None:
        return {**base, "texto": None, "pix": None, "retirada": True}
    pix = (
        {"chave": linha["pix_chave"], "tipo": linha["pix_tipo"], "nome": linha["pix_nome"]}
        if linha["pix_chave"]
        else None
    )
    return {**base, "texto": linha["texto"], "pix": pix, "retirada": False}


def gravar(
    conexao: Conexao,
    textos: dict[TipoDoBot, str],
    tipo: TipoDoBot,
    atendimento: Any,
    agora: datetime,
    *,
    previsto: datetime | None = None,
) -> MensagemNova:
    """Monta e grava a mensagem `tipo` do atendimento. `previsto` só com a previsão ligada.

    Com `{pix}` no texto e uma chave cadastrada, guarda também a chave, o tipo e o nome usados:
    o botão "Copiar chave PIX" continua certo mesmo se o admin trocar a chave depois.
    """
    modelo = textos[tipo]
    valor = formatar_reais(atendimento["preco_centavos"])
    pix = ler_pix(conexao) if usa_variavel(modelo, "pix") else None
    texto = montar(
        modelo,
        {
            "nome": atendimento["nome_cliente"],
            "placa": atendimento["placa"],
            "modelo": atendimento["modelo"],
            "tipo_lavagem": atendimento["servico_nome"],
            "valor": valor,
            "previsao": texto_da_previsao(previsto),
            "pix": texto_do_pix(pix, valor),
            "link": link_de_acompanhamento(atendimento),
            "hora": texto_da_hora(atendimento["concluido_em"]),
        },
    )
    cursor = conexao.execute(
        "INSERT INTO mensagens_bot "
        "(atendimento_id, usuario_id, tipo, texto, criado_em, pix_chave, pix_tipo, pix_nome) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            atendimento["id"],
            atendimento["usuario_id"],
            tipo,
            texto,
            iso(agora),
            pix.chave if pix else None,
            pix.tipo if pix else None,
            pix.nome if pix else None,
        ),
    )
    linha = conexao.execute(
        "SELECT * FROM mensagens_bot WHERE id = ?", (cursor.lastrowid,)
    ).fetchone()
    return MensagemNova(atendimento["usuario_id"], para_dict(linha))


def formatar_data_hora(iso_utc: str) -> str:
    """ "2027-03-10T12:05:00+00:00" → "10/03/2027 - 09:05" (DD/MM/AAAA - HH:MM, fuso de Recife)."""
    return f"{datetime.fromisoformat(iso_utc).astimezone(settings.fuso):%d/%m/%Y - %H:%M}"


def valores_da_entrega(atendimento: Any) -> dict[str, str]:
    """SOMENTE as 6 variáveis da entrega. Nada de valor, forma de pagamento, número do
    atendimento, CNPJ nem permanência: o que não está aqui não tem como entrar no texto."""
    return {
        "nome": atendimento["nome_cliente"],
        "modelo": atendimento["modelo"],
        "placa": atendimento["placa"],
        "tipo_lavagem": atendimento["servico_nome"],
        "data_entrada": formatar_data_hora(atendimento["chegada_em"]),
        "data_saida": formatar_data_hora(atendimento["entregue_em"]),
    }


def gravar_entrega(
    conexao: Conexao, textos: dict[TipoDoBot, str], atendimento: Any, agora: datetime
) -> MensagemNova:
    """A mensagem de agradecimento, na transação do `concluido → entregue` (sem PIX)."""
    texto = montar(textos["entrega"], valores_da_entrega(atendimento), VARIAVEIS_DA_ENTREGA)
    cursor = conexao.execute(
        "INSERT INTO mensagens_bot (atendimento_id, usuario_id, tipo, texto, criado_em) "
        "VALUES (?, ?, 'entrega', ?, ?)",
        (atendimento["id"], atendimento["usuario_id"], texto, iso(agora)),
    )
    linha = conexao.execute(
        "SELECT * FROM mensagens_bot WHERE id = ?", (cursor.lastrowid,)
    ).fetchone()
    return MensagemNova(atendimento["usuario_id"], para_dict(linha))


def atendimento_do_chat(conexao: Conexao, usuario_id: int) -> Any:
    """O atendimento cujo chat o cliente vê: o ativo; sem ativo, o mais recente da conta se ele
    foi entregue (o agradecimento fica na tela até o cliente agendar de novo). Senão, None."""
    ativo = atendimentos.ativo_do_cliente(conexao, usuario_id)
    if ativo is not None:
        return ativo
    ultimo = conexao.execute(
        "SELECT * FROM atendimentos WHERE usuario_id = ? ORDER BY criado_em DESC, id DESC LIMIT 1",
        (usuario_id,),
    ).fetchone()
    return ultimo if ultimo is not None and ultimo["status"] == "entregue" else None


def chat_do_cliente(conexao: Conexao, usuario_id: int) -> list[dict[str, Any]]:
    atendimento = atendimento_do_chat(conexao, usuario_id)
    return do_atendimento(conexao, atendimento["id"]) if atendimento is not None else []


def retirar(
    conexao: Conexao, atendimento_id: int, tipo: TipoDoBot, agora: datetime
) -> MensagemRetirada | None:
    """Marca como retirada a última mensagem `tipo` ainda visível do atendimento (o desfazer da
    ação que a gerou). Não apaga: o histórico continua no banco."""
    linha = conexao.execute(
        "SELECT id, usuario_id FROM mensagens_bot "
        "WHERE atendimento_id = ? AND tipo = ? AND retirada_em IS NULL "
        "ORDER BY criado_em DESC, id DESC LIMIT 1",
        (atendimento_id, tipo),
    ).fetchone()
    if linha is None:
        return None
    conexao.execute(
        "UPDATE mensagens_bot SET retirada_em = ? WHERE id = ?", (iso(agora), linha["id"])
    )
    atualizada = conexao.execute(
        "SELECT * FROM mensagens_bot WHERE id = ?", (linha["id"],)
    ).fetchone()
    return MensagemRetirada(linha["usuario_id"], para_dict(atualizada))


def do_atendimento(conexao: Conexao, atendimento_id: int) -> list[dict[str, Any]]:
    """Todas, da mais antiga para a mais nova. As retiradas vêm com `retirada: true`, sem o
    texto nem o PIX: a tela mostra "Esta mensagem foi cancelada pelo lava-jato." no lugar."""
    linhas = conexao.execute(
        "SELECT * FROM mensagens_bot WHERE atendimento_id = ? ORDER BY criado_em, id",
        (atendimento_id,),
    ).fetchall()
    return [para_dict(linha) for linha in linhas]
