"""GET /horarios-disponiveis: a grade de um dia com as vagas livres de cada horário."""

from dataclasses import asdict
from datetime import date
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.relogio import AgoraDep
from app.modulos.agenda.regras import MENSAGENS
from app.modulos.agenda.servico import montar_grade
from app.modulos.atendimentos.varredura import varrer_nao_compareceu
from app.modulos.autenticacao.dependencias import ConexaoDep, UsuarioLogadoDep
from app.modulos.configuracoes.repositorio import ler_configuracoes
from app.modulos.tempo_real.dependencias import HubDep

router = APIRouter(tags=["agenda"])


class HorarioDisponivel(BaseModel):
    horario: str  # "HH:MM" em Recife
    vagas_livres: int  # 0 = lotado


class MotivoSemHorario(BaseModel):
    codigo: str  # dia_fechado, data_passada, alem_do_horizonte, horarios_de_hoje_acabaram
    mensagem: str


class GradeDoDia(BaseModel):
    data: date
    capacidade: int  # vagas por horário
    horarios: list[HorarioDisponivel]
    motivo: MotivoSemHorario | None  # preenchido quando a lista vem vazia


@router.get(
    "/horarios-disponiveis",
    response_model=GradeDoDia,
    summary="Horários de um dia e as vagas livres",
)
def horarios_disponiveis(
    data: date, _: UsuarioLogadoDep, conexao: ConexaoDep, agora: AgoraDep, hub: HubDep
) -> Any:
    """Só os horários dentro da janela (antecedência e horizonte, fuso de Recife).

    Dia fechado, data passada ou além do horizonte → lista vazia com o `motivo`.
    """
    varrer_nao_compareceu(conexao, agora, hub)
    grade = montar_grade(conexao, ler_configuracoes(conexao), data, agora)
    motivo = (
        None
        if grade.motivo is None
        else {"codigo": grade.motivo.value, "mensagem": MENSAGENS[grade.motivo]}
    )
    return {
        "data": grade.data,
        "capacidade": grade.capacidade,
        "horarios": [asdict(h) for h in grade.horarios],
        "motivo": motivo,
    }
