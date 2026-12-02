"""SQL de `atendimentos` e `atendimento_eventos`. Sempre parametrizado; quem chama faz o commit."""

from datetime import date, datetime, timedelta
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from app.core.banco import Conexao
from app.core.erros import ErroApp
from app.modulos.atendimentos.transicoes import STATUS_ATIVOS, STATUS_QUE_OCUPAM_VAGA
from app.modulos.autenticacao.repositorio import iso


def _marcadores(valores: tuple[str, ...]) -> str:
    return ", ".join("%s" for _ in valores)


_OCUPAM = f"status IN ({_marcadores(STATUS_QUE_OCUPAM_VAGA)})"
_ATIVOS = f"status IN ({_marcadores(STATUS_ATIVOS)})"

_PEDIDO_ATIVO = ErroApp(
    409, "pedido_ativo", "Você já tem uma lavagem marcada. Remarque ou cancele a atual"
)
_PLACA_ATIVA = ErroApp(409, "placa_ativa", "Essa placa já tem uma lavagem marcada ou em andamento")


def ocupados_por_horario(conexao: Conexao, dia: date) -> dict[str, int]:
    linhas = conexao.execute(
        "SELECT horario_agendado AS h, COUNT(*) AS n FROM atendimentos "
        f"WHERE data_agendada = %s AND horario_agendado IS NOT NULL AND {_OCUPAM} "
        "GROUP BY horario_agendado",
        (dia.isoformat(), *STATUS_QUE_OCUPAM_VAGA),
    ).fetchall()
    return {linha["h"]: int(linha["n"]) for linha in linhas}


def ocupados_no_horario(
    conexao: Conexao, dia: date, horario: str, exceto_id: int | None = None
) -> int:
    linha = conexao.execute(
        "SELECT COUNT(*) AS n FROM atendimentos "
        f"WHERE data_agendada = %s AND horario_agendado = %s AND {_OCUPAM} AND id <> %s",
        (dia.isoformat(), horario, *STATUS_QUE_OCUPAM_VAGA, exceto_id or 0),
    ).fetchone()
    return int(linha["n"])


def recusar_se_ocupado(
    conexao: Conexao, *, usuario_id: int | None, placa: str, exceto_id: int | None = None
) -> None:
    """P2: um pedido ativo por conta (409 `pedido_ativo`) e por placa (409 `placa_ativa`)."""
    if usuario_id is not None:
        linha = conexao.execute(
            f"SELECT 1 FROM atendimentos WHERE usuario_id = %s AND {_ATIVOS} AND id <> %s",
            (usuario_id, *STATUS_ATIVOS, exceto_id or 0),
        ).fetchone()
        if linha is not None:
            raise _PEDIDO_ATIVO
    linha = conexao.execute(
        f"SELECT 1 FROM atendimentos WHERE placa = %s AND {_ATIVOS} AND id <> %s",
        (placa, *STATUS_ATIVOS, exceto_id or 0),
    ).fetchone()
    if linha is not None:
        raise _PLACA_ATIVA


def eh_cliente_novo(conexao: Conexao, *, usuario_id: int | None, placa: str) -> bool:
    """Seção 7, regra 2: conta sem atendimento concluído; no balcão (sem conta), a placa."""
    if usuario_id is not None:
        sql, valor = "usuario_id = %s", usuario_id
    else:
        sql, valor = "placa = %s", placa
    linha = conexao.execute(
        f"SELECT 1 FROM atendimentos WHERE {sql} AND concluido_em IS NOT NULL LIMIT 1", (valor,)
    ).fetchone()
    return linha is None


def inserir(conexao: Conexao, campos: dict[str, Any]) -> int:
    """Insere o atendimento. Violação dos índices da P2 (corrida) vira o 409 certo."""
    colunas = ", ".join(campos)
    try:
        linha = conexao.execute(
            f"INSERT INTO atendimentos ({colunas}) VALUES ({_marcadores(tuple(campos))}) "
            "RETURNING id",
            tuple(campos.values()),
        ).fetchone()
    except psycopg.errors.UniqueViolation as erro:
        indice = erro.diag.constraint_name
        if indice == "idx_atend_usuario_ativo":
            raise _PEDIDO_ATIVO from erro
        if indice == "idx_atend_placa_ativa":
            raise _PLACA_ATIVA from erro
        raise
    return int(linha["id"])


def registrar_evento(
    conexao: Conexao,
    *,
    atendimento_id: int,
    tipo: str,
    em: datetime,
    usuario_id: int | None,
    status_de: str | None = None,
    status_para: str | None = None,
    detalhe: dict[str, Any] | None = None,
) -> None:
    conexao.execute(
        "INSERT INTO atendimento_eventos "
        "(atendimento_id, tipo, status_de, status_para, em, usuario_id, detalhe) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (
            atendimento_id,
            tipo,
            status_de,
            status_para,
            iso(em),
            usuario_id,
            Jsonb(detalhe) if detalhe is not None else None,
        ),
    )


def buscar(conexao: Conexao, atendimento_id: int) -> Any:
    return conexao.execute("SELECT * FROM atendimentos WHERE id = %s", (atendimento_id,)).fetchone()


def listar(
    conexao: Conexao,
    *,
    usuario_id: int | None = None,
    dia: date | None = None,
    status: list[str] | None = None,
    ativo: bool | None = None,
    placa_contem: str | None = None,
) -> list[Any]:
    """Com `usuario_id` (cliente): só os dele, o mais recente primeiro.

    Sem ele (equipe): pela ordem da agenda (dia, horário marcado, chegada), com o balcão
    (sem horário) depois dos agendados do mesmo dia. `placa_contem` já vem normalizada
    (só A-Z e 0-9), então não carrega curingas do LIKE.
    """
    condicoes: list[str] = []
    valores: list[Any] = []
    if usuario_id is not None:
        condicoes.append("usuario_id = %s")
        valores.append(usuario_id)
    if dia is not None:
        condicoes.append("data_agendada = %s")
        valores.append(dia.isoformat())
    if status:
        condicoes.append(f"status IN ({_marcadores(tuple(status))})")
        valores.extend(status)
    if ativo is not None:
        condicoes.append(_ATIVOS if ativo else f"NOT {_ATIVOS}")
        valores.extend(STATUS_ATIVOS)
    if placa_contem:
        condicoes.append("placa LIKE %s")
        valores.append(f"%{placa_contem}%")
    onde = f" WHERE {' AND '.join(condicoes)}" if condicoes else ""
    ordem = (
        "criado_em DESC, id DESC"
        if usuario_id is not None
        else "data_agendada, horario_agendado NULLS LAST, chegada_em NULLS FIRST, id"
    )
    return conexao.execute(
        f"SELECT * FROM atendimentos{onde} ORDER BY {ordem}", tuple(valores)
    ).fetchall()


def mudar_status(
    conexao: Conexao,
    atendimento_id: int,
    *,
    de: str,
    para: str,
    agora: datetime,
    extras: dict[str, Any] | None = None,
) -> bool:
    """UPDATE condicional ao status atual. False = outro operador mudou antes (status_mudou)."""
    colunas = {"status": para, "atualizado_em": iso(agora), **(extras or {})}
    sets = ", ".join(f"{coluna} = %s" for coluna in colunas)
    cursor = conexao.execute(
        f"UPDATE atendimentos SET {sets} WHERE id = %s AND status = %s",
        (*colunas.values(), atendimento_id, de),
    )
    return cursor.rowcount == 1


def remarcar(
    conexao: Conexao,
    atendimento_id: int,
    *,
    dia: date,
    horario: str,
    agendado_para: datetime,
    agora: datetime,
) -> bool:
    cursor = conexao.execute(
        "UPDATE atendimentos SET data_agendada = %s, horario_agendado = %s, agendado_para = %s, "
        "atualizado_em = %s WHERE id = %s AND status = 'agendado'",
        (dia.isoformat(), horario, iso(agendado_para), iso(agora), atendimento_id),
    )
    return cursor.rowcount == 1


def marcar_nao_compareceu_vencidos(conexao: Conexao, agora: datetime, tolerancia_min: int) -> int:
    """`agendado` sem check-in depois de `agendado_para + tolerância` → `nao_compareceu`.

    Idempotente: só pega quem ainda está `agendado`, e cada UPDATE é condicional ao status.
    O evento fica com usuário nulo (sistema) e motivo "automático". Devolve quantos mudaram.
    """
    limite = iso(agora - timedelta(minutes=tolerancia_min))
    vencidos = conexao.execute(
        "SELECT id FROM atendimentos WHERE status = 'agendado' AND agendado_para < %s", (limite,)
    ).fetchall()
    mudaram = 0
    for linha in vencidos:
        if mudar_status(
            conexao,
            linha["id"],
            de="agendado",
            para="nao_compareceu",
            agora=agora,
            extras={"nao_compareceu_em": iso(agora)},
        ):
            registrar_evento(
                conexao,
                atendimento_id=linha["id"],
                tipo="status",
                em=agora,
                usuario_id=None,
                status_de="agendado",
                status_para="nao_compareceu",
                detalhe={"motivo": "automático"},
            )
            mudaram += 1
    return mudaram


def ha_vencidos(conexao: Conexao, agora: datetime, tolerancia_min: int) -> bool:
    limite = iso(agora - timedelta(minutes=tolerancia_min))
    linha = conexao.execute(
        "SELECT 1 FROM atendimentos WHERE status = 'agendado' AND agendado_para < %s LIMIT 1",
        (limite,),
    ).fetchone()
    return linha is not None


# --- Fila (seção 7) ----------------------------------------------------------------------


def listar_por_status(conexao: Conexao, status: str) -> list[Any]:
    """Todos os atendimentos num status, na ordem de chegada (a fila reordena depois)."""
    return conexao.execute(
        "SELECT * FROM atendimentos WHERE status = %s ORDER BY chegada_em, id", (status,)
    ).fetchall()


def contar_em_lavagem(conexao: Conexao) -> int:
    linha = conexao.execute(
        "SELECT COUNT(*) AS n FROM atendimentos WHERE status = 'em_lavagem'"
    ).fetchone()
    return int(linha["n"])


def iniciados_desde(conexao: Conexao, inicio: datetime) -> list[Any]:
    """Quem foi para a vaga a partir de `inicio` (o começo do dia em Recife, D6)."""
    return conexao.execute(
        "SELECT id, iniciado_em, cliente_novo FROM atendimentos "
        "WHERE iniciado_em IS NOT NULL AND iniciado_em >= %s ORDER BY iniciado_em DESC, id DESC",
        (iso(inicio),),
    ).fetchall()


def prontos_para_entrega(conexao: Conexao) -> list[Any]:
    """Todo `concluido` ainda não entregue, de qualquer dia (o carro pronto ontem continua na
    lista até sair), o mais recente primeiro."""
    return conexao.execute(
        "SELECT * FROM atendimentos WHERE status = 'concluido' ORDER BY concluido_em DESC, id DESC"
    ).fetchall()


def ativo_do_cliente(conexao: Conexao, usuario_id: int) -> Any:
    """O pedido ativo da conta (P2: no máximo um)."""
    return conexao.execute(
        f"SELECT * FROM atendimentos WHERE usuario_id = %s AND {_ATIVOS} LIMIT 1",
        (usuario_id, *STATUS_ATIVOS),
    ).fetchone()


def ativos_de_clientes(conexao: Conexao) -> list[Any]:
    """O pedido ativo de cada conta de cliente (o balcão não tem conta e fica de fora)."""
    return conexao.execute(
        f"SELECT * FROM atendimentos WHERE usuario_id IS NOT NULL AND {_ATIVOS}",
        STATUS_ATIVOS,
    ).fetchall()
