"""Leituras do histórico do admin (seção 10.4). Cada lista faz duas consultas: a contagem de tudo
que passa nos filtros e a página pedida (LIMIT/OFFSET). O período tem no máximo 31 dias, então as
consultas ficam leves sem índice novo (ver seção 19).

- Atendimentos: pelo dia do atendimento (`data_agendada`; no balcão é o dia da chegada).
- Busca: parte da placa (maiúsculas, hífen e espaço não importam) OU parte do nome, sem diferença
  de maiúsculas e acentos. O acento sai no Python (`sem_acento`) e no SQL com `translate`, sem
  depender de extensão no banco.
- Operador: quem iniciou, concluiu ou entregou (algum evento dele levando a um desses status).
- Mudanças de configuração e avisos: pelo instante (`alterado_em`, `criado_em`), com o
  período de Recife convertido para UTC (`intervalo_em_utc`).
"""

import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from app.core.banco import Conexao
from app.modulos.atendimentos.regras import trecho_de_placa

COM_ACENTO = "áàâãäéèêëíìîïóòôõöúùûüçñ"
SEM_ACENTO = "aaaaaeeeeiiiiooooouuuucn"


def sem_acento(texto: str) -> str:
    """ "  JOSÉ  " → "jose": minúsculas, sem acento e sem espaço nas pontas."""
    decomposto = unicodedata.normalize("NFKD", texto.strip().lower())
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def _like(trecho: str) -> str:
    """O trecho dentro de um LIKE, com os curingas digitados tratados como texto."""
    escapado = trecho.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escapado}%"


@dataclass(frozen=True)
class FiltroDeAtendimentos:
    de: date
    ate: date
    status: tuple[str, ...] = ()
    servico_id: int | None = None
    operador_id: int | None = None
    busca: str | None = None


def _onde(filtro: FiltroDeAtendimentos) -> tuple[str, list[Any]]:
    condicoes = ["a.data_agendada BETWEEN %s AND %s"]
    valores: list[Any] = [filtro.de.isoformat(), filtro.ate.isoformat()]
    if filtro.status:
        condicoes.append(f"a.status IN ({', '.join(['%s'] * len(filtro.status))})")
        valores.extend(filtro.status)
    if filtro.servico_id is not None:
        condicoes.append("a.servico_id = %s")
        valores.append(filtro.servico_id)
    if filtro.operador_id is not None:
        condicoes.append(
            "EXISTS (SELECT 1 FROM atendimento_eventos e WHERE e.atendimento_id = a.id "
            "AND e.tipo = 'status' AND e.usuario_id = %s "
            "AND e.status_para IN ('em_lavagem', 'concluido', 'entregue'))"
        )
        valores.append(filtro.operador_id)
    if filtro.busca:
        partes = [f"translate(lower(a.nome_cliente), '{COM_ACENTO}', '{SEM_ACENTO}') LIKE %s"]
        valores.append(_like(sem_acento(filtro.busca)))
        if placa := trecho_de_placa(filtro.busca):
            partes.append("a.placa LIKE %s")
            valores.append(_like(placa))
        condicoes.append(f"({' OR '.join(partes)})")
    return " AND ".join(condicoes), valores


def listar_atendimentos(
    conexao: Conexao, filtro: FiltroDeAtendimentos, pagina: int, por_pagina: int
) -> tuple[int, list[Any]]:
    """O total e a página: o mais recente primeiro (dia, depois chegada, horário ou criação)."""
    onde, valores = _onde(filtro)
    total = conexao.execute(
        f"SELECT COUNT(*) AS n FROM atendimentos a WHERE {onde}", tuple(valores)
    ).fetchone()["n"]
    linhas = conexao.execute(
        f"SELECT a.* FROM atendimentos a WHERE {onde} "
        "ORDER BY a.data_agendada DESC, COALESCE(a.chegada_em, a.agendado_para, a.criado_em) DESC, "
        "a.id DESC LIMIT %s OFFSET %s",
        (*valores, por_pagina, (pagina - 1) * por_pagina),
    ).fetchall()
    return int(total), linhas


def eventos_do_atendimento(conexao: Conexao, atendimento_id: int) -> list[dict[str, Any]]:
    linhas = conexao.execute(
        "SELECT e.id, e.em, e.tipo, e.status_de, e.status_para, e.detalhe, e.usuario_id, u.nome "
        "FROM atendimento_eventos e LEFT JOIN usuarios u ON u.id = e.usuario_id "
        "WHERE e.atendimento_id = %s ORDER BY e.em, e.id",
        (atendimento_id,),
    ).fetchall()
    return [
        {
            "id": linha["id"],
            "em": linha["em"],
            "tipo": linha["tipo"],
            "status_de": linha["status_de"],
            "status_para": linha["status_para"],
            "usuario": (
                {"id": linha["usuario_id"], "nome": linha["nome"]}
                if linha["usuario_id"] is not None
                else None
            ),
            "detalhe": linha["detalhe"],
        }
        for linha in linhas
    ]


_AVISO = (
    "SELECT n.id, n.atendimento_id, a.nome_cliente, a.placa, n.tipo, n.status, n.erro_codigo, "
    "n.erro, n.tentativas, n.criado_em, n.atualizado_em "
    "FROM notificacoes n JOIN atendimentos a ON a.id = n.atendimento_id"
)


def avisos_do_atendimento(conexao: Conexao, atendimento_id: int) -> list[Any]:
    return conexao.execute(
        f"{_AVISO} WHERE n.atendimento_id = %s ORDER BY n.criado_em, n.id", (atendimento_id,)
    ).fetchall()


def listar_avisos(
    conexao: Conexao,
    inicio: datetime,
    fim: datetime,
    status: tuple[str, ...],
    tipo: str | None,
    pagina: int,
    por_pagina: int,
) -> tuple[int, list[Any]]:
    """Avisos criados em [inicio, fim), o mais recente primeiro."""
    condicoes = ["n.criado_em >= %s AND n.criado_em < %s"]
    valores: list[Any] = [inicio, fim]
    if status:
        condicoes.append(f"n.status IN ({', '.join(['%s'] * len(status))})")
        valores.extend(status)
    if tipo is not None:
        condicoes.append("n.tipo = %s")
        valores.append(tipo)
    onde = " AND ".join(condicoes)
    total = conexao.execute(
        f"SELECT COUNT(*) AS n FROM notificacoes n WHERE {onde}", tuple(valores)
    ).fetchone()["n"]
    linhas = conexao.execute(
        f"{_AVISO} WHERE {onde} ORDER BY n.criado_em DESC, n.id DESC LIMIT %s OFFSET %s",
        (*valores, por_pagina, (pagina - 1) * por_pagina),
    ).fetchall()
    return int(total), linhas


# As duas tabelas de histórico numa lista só: configurações e o tempo de cada tipo de lavagem.
_MUDANCAS = (
    "SELECT 'c' || h.id AS id, 'configuracao' AS origem, h.chave, NULL::bigint AS servico_id, "
    "NULL AS servico_nome, h.valor_anterior, h.valor_novo, h.alterado_em AS em, h.usuario_id, "
    "u.nome, h.motivo, h.id AS ordem "
    "FROM configuracoes_historico h LEFT JOIN usuarios u ON u.id = h.usuario_id "
    "WHERE h.alterado_em >= %s AND h.alterado_em < %s "
    "UNION ALL "
    "SELECT 's' || h.id, 'servico', h.campo, h.servico_id, s.nome, h.valor_anterior, "
    "h.valor_novo, h.alterado_em, h.usuario_id, u.nome, NULL, h.id "
    "FROM servicos_historico h JOIN servicos s ON s.id = h.servico_id "
    "LEFT JOIN usuarios u ON u.id = h.usuario_id "
    "WHERE h.alterado_em >= %s AND h.alterado_em < %s"
)


def listar_mudancas(
    conexao: Conexao, inicio: datetime, fim: datetime, pagina: int, por_pagina: int
) -> tuple[int, list[dict[str, Any]]]:
    """Mudanças feitas em [inicio, fim), a mais recente primeiro."""
    intervalo = (inicio, fim, inicio, fim)
    total = conexao.execute(f"SELECT COUNT(*) AS n FROM ({_MUDANCAS}) m", intervalo).fetchone()["n"]
    linhas = conexao.execute(
        f"SELECT * FROM ({_MUDANCAS}) m ORDER BY m.em DESC, m.origem, m.ordem DESC "
        "LIMIT %s OFFSET %s",
        (*intervalo, por_pagina, (pagina - 1) * por_pagina),
    ).fetchall()
    return int(total), [
        {
            "id": linha["id"],
            "origem": linha["origem"],
            "chave": linha["chave"],
            "servico_id": linha["servico_id"],
            "servico_nome": linha["servico_nome"],
            "valor_anterior": linha["valor_anterior"],
            "valor_novo": linha["valor_novo"],
            "em": linha["em"],
            "usuario": (
                {"id": linha["usuario_id"], "nome": linha["nome"]}
                if linha["usuario_id"] is not None
                else None
            ),
            "motivo": linha["motivo"],
        }
        for linha in linhas
    ]
