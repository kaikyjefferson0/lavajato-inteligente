"""Regras puras da agenda: grade do dia (P1), janela de agendamento (P3) e o "hoje" de Recife.

Sem FastAPI, sem banco e sem relógio: o "agora" e o fuso chegam por parâmetro.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Funcionamento:
    abertura: time
    fechamento: time
    intervalo_min: int
    dias_semana: frozenset[int]  # ISO: 1 = segunda
    antecedencia_min: int
    horizonte_dias: int


class Motivo(StrEnum):
    """Por que um dia ou horário não aceita agendamento (o código vai para a API)."""

    DIA_FECHADO = "dia_fechado"
    DATA_PASSADA = "data_passada"
    ALEM_DO_HORIZONTE = "alem_do_horizonte"
    HORARIOS_DE_HOJE_ACABARAM = "horarios_de_hoje_acabaram"


MENSAGENS: dict[Motivo, str] = {
    Motivo.DIA_FECHADO: "O lava-jato não abre neste dia",
    Motivo.DATA_PASSADA: "Essa data já passou",
    Motivo.ALEM_DO_HORIZONTE: "Ainda não dá para agendar com tanta antecedência",
    Motivo.HORARIOS_DE_HOJE_ACABARAM: "Os horários de hoje já acabaram",
}


def hoje_local(agora: datetime, fuso: ZoneInfo) -> date:
    return agora.astimezone(fuso).date()


def inicio_em_utc(dia: date, horario: time, fuso: ZoneInfo) -> datetime:
    """Início do horário marcado (hora local de Recife) convertido para UTC."""
    return datetime.combine(dia, horario, tzinfo=fuso).astimezone(UTC)


def grade_do_dia(f: Funcionamento, dia: date) -> list[time]:
    """Horários de início do dia, de `abertura` até antes de `fechamento`; [] em dia fechado."""
    if dia.isoweekday() not in f.dias_semana:
        return []
    horarios: list[time] = []
    atual = datetime.combine(dia, f.abertura)
    fim = datetime.combine(dia, f.fechamento)
    passo = timedelta(minutes=f.intervalo_min)
    while atual < fim:
        horarios.append(atual.time())
        atual += passo
    return horarios


def primeiro_inicio_aceito(f: Funcionamento, agora: datetime) -> datetime:
    return agora + timedelta(minutes=f.antecedencia_min)


def motivo_da_data(f: Funcionamento, dia: date, agora: datetime, fuso: ZoneInfo) -> Motivo | None:
    """Motivo de a data inteira não aceitar agendamento (janela ou funcionamento), ou None."""
    hoje = hoje_local(agora, fuso)
    if dia < hoje:
        return Motivo.DATA_PASSADA
    if dia > hoje + timedelta(days=f.horizonte_dias):
        return Motivo.ALEM_DO_HORIZONTE
    if dia.isoweekday() not in f.dias_semana:
        return Motivo.DIA_FECHADO
    return None


def horarios_na_janela(f: Funcionamento, dia: date, agora: datetime, fuso: ZoneInfo) -> list[time]:
    """Horários do dia que ainda aceitam agendamento (início ≥ agora + antecedência)."""
    if motivo_da_data(f, dia, agora, fuso) is not None:
        return []
    limite = primeiro_inicio_aceito(f, agora)
    return [h for h in grade_do_dia(f, dia) if inicio_em_utc(dia, h, fuso) >= limite]


class ErroDeHorario(StrEnum):
    """Os dois 422 da agenda (seção 6.5)."""

    FORA_DA_JANELA = "fora_da_janela"
    FORA_DO_FUNCIONAMENTO = "fora_do_funcionamento"


def conferir_horario(
    f: Funcionamento, dia: date, horario: time, agora: datetime, fuso: ZoneInfo
) -> ErroDeHorario | None:
    """None se dá para agendar em `dia` às `horario`; senão, o código do 422.

    Ordem: data fora da janela (passada ou além do horizonte) → dia fechado ou horário fora
    da grade → início antes de agora + antecedência (inclui horário que já passou).
    """
    motivo = motivo_da_data(f, dia, agora, fuso)
    if motivo in (Motivo.DATA_PASSADA, Motivo.ALEM_DO_HORIZONTE):
        return ErroDeHorario.FORA_DA_JANELA
    if motivo is Motivo.DIA_FECHADO or horario not in grade_do_dia(f, dia):
        return ErroDeHorario.FORA_DO_FUNCIONAMENTO
    if inicio_em_utc(dia, horario, fuso) < primeiro_inicio_aceito(f, agora):
        return ErroDeHorario.FORA_DA_JANELA
    return None
