"""Relatório financeiro e operacional de um período (seção 10.3).

Conta só os atendimentos `entregue`, pelo dia de `entregue_em` em Recife: o pagamento só existe na
entrega, então um carro pronto e não retirado ainda não é faturamento. Desfazer a entrega limpa
`entregue_em`, e o atendimento sai do relatório sozinho.

O valor é o `preco_centavos` gravado no atendimento quando ele foi criado (agendamento ou balcão):
mudar o preço de um tipo não muda o faturamento do passado.

Duas leituras (os entregues do intervalo e os eventos de início e conclusão deles); as somas,
médias e medianas são feitas aqui, em Python.
"""

import statistics
from collections.abc import Iterable
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.core.banco import Conexao
from app.modulos.autenticacao.repositorio import iso
from app.modulos.relatorios.periodo import dias_do_periodo, intervalo_em_utc

FORMAS_DE_PAGAMENTO = ("pix", "dinheiro", "debito", "credito")

_ENTREGUES = (
    "SELECT id, servico_id, servico_nome, preco_centavos, forma_pagamento, "
    "chegada_em, iniciado_em, concluido_em, entregue_em "
    "FROM atendimentos WHERE status = 'entregue' AND entregue_em >= %s AND entregue_em < %s "
    "ORDER BY entregue_em, id"
)

# Início (aguardando → em_lavagem) e conclusão (em_lavagem → concluido) dos entregues do intervalo.
# Na ordem em que aconteceram: o último de cada tipo é o que valeu (os desfazer voltam o status).
_EVENTOS = (
    "SELECT e.atendimento_id, e.status_para, e.usuario_id, u.nome "
    "FROM atendimento_eventos e LEFT JOIN usuarios u ON u.id = e.usuario_id "
    "WHERE e.tipo = 'status' AND ("
    "(e.status_de = 'aguardando' AND e.status_para = 'em_lavagem') OR "
    "(e.status_de = 'em_lavagem' AND e.status_para = 'concluido')) "
    "AND e.atendimento_id IN (SELECT id FROM atendimentos "
    "WHERE status = 'entregue' AND entregue_em >= %s AND entregue_em < %s) "
    "ORDER BY e.em, e.id"
)


def _minutos(inicio: str | None, fim: str | None) -> float | None:
    if inicio is None or fim is None:
        return None
    return (datetime.fromisoformat(fim) - datetime.fromisoformat(inicio)).total_seconds() / 60


def _resumo(valores: Iterable[float | None]) -> dict[str, int | None]:
    """Média e mediana em minutos inteiros; None sem nenhum valor."""
    lista = [v for v in valores if v is not None]
    if not lista:
        return {"media": None, "mediana": None}
    return {"media": round(statistics.fmean(lista)), "mediana": round(statistics.median(lista))}


def _ticket(faturamento: int, quantidade: int) -> int:
    """Faturamento ÷ quantidade, arredondado para o centavo mais próximo; 0 sem atendimentos."""
    return (faturamento + quantidade // 2) // quantidade if quantidade else 0


def montar_relatorio(conexao: Conexao, de: date, ate: date, fuso: ZoneInfo) -> dict[str, Any]:
    inicio, fim = intervalo_em_utc(de, ate, fuso)
    limites = (iso(inicio), iso(fim))
    entregues = conexao.execute(_ENTREGUES, limites).fetchall()

    por_dia = {
        dia: {"faturamento_centavos": 0, "atendimentos": 0} for dia in dias_do_periodo(de, ate)
    }
    por_tipo: dict[int, dict[str, Any]] = {}
    por_forma = {f: {"faturamento_centavos": 0, "atendimentos": 0} for f in FORMAS_DE_PAGAMENTO}
    faturamento = 0
    for linha in entregues:
        valor = linha["preco_centavos"]
        faturamento += valor
        dia = datetime.fromisoformat(linha["entregue_em"]).astimezone(fuso).date()
        por_dia[dia]["faturamento_centavos"] += valor
        por_dia[dia]["atendimentos"] += 1
        tipo = por_tipo.setdefault(
            linha["servico_id"],
            {"servico_id": linha["servico_id"], "atendimentos": 0, "faturamento_centavos": 0},
        )
        tipo["nome"] = linha["servico_nome"]  # o nome da entrega mais recente do tipo
        tipo["atendimentos"] += 1
        tipo["faturamento_centavos"] += valor
        forma = por_forma.get(linha["forma_pagamento"])
        if forma is not None:
            forma["faturamento_centavos"] += valor
            forma["atendimentos"] += 1

    # O último início e a última conclusão de cada atendimento: um início desfeito não conta.
    ultimos: dict[tuple[int, str], tuple[int, str]] = {}
    for evento in conexao.execute(_EVENTOS, limites).fetchall():
        if evento["usuario_id"] is not None:
            ultimos[(evento["atendimento_id"], evento["status_para"])] = (
                evento["usuario_id"],
                evento["nome"] or "",
            )
    por_operador: dict[int, dict[str, Any]] = {}
    for (_, para), (usuario_id, nome) in ultimos.items():
        operador = por_operador.setdefault(
            usuario_id, {"usuario_id": usuario_id, "nome": nome, "iniciados": 0, "concluidos": 0}
        )
        operador["iniciados" if para == "em_lavagem" else "concluidos"] += 1

    quantidade = len(entregues)
    return {
        "de": de,
        "ate": ate,
        "totais": {
            "faturamento_centavos": faturamento,
            "atendimentos": quantidade,
            "ticket_medio_centavos": _ticket(faturamento, quantidade),
        },
        "por_dia": [{"data": dia, **valores} for dia, valores in por_dia.items()],
        "por_tipo": sorted(
            por_tipo.values(), key=lambda t: (-t["faturamento_centavos"], t["nome"])
        ),
        "por_forma": [{"forma": f, **valores} for f, valores in por_forma.items()],
        "tempos_min": {
            "espera": _resumo(_minutos(e["chegada_em"], e["iniciado_em"]) for e in entregues),
            "lavagem": _resumo(_minutos(e["iniciado_em"], e["concluido_em"]) for e in entregues),
            "permanencia": _resumo(_minutos(e["chegada_em"], e["entregue_em"]) for e in entregues),
        },
        "por_operador": sorted(
            por_operador.values(),
            key=lambda o: (-(o["iniciados"] + o["concluidos"]), o["nome"], o["usuario_id"]),
        ),
    }
