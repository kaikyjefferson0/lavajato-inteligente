"""Junta as regras puras da agenda com o banco: grade com vagas e a reserva de um horário."""

from dataclasses import dataclass
from datetime import date, datetime, time

from app.core.banco import Conexao
from app.core.config import settings
from app.core.erros import ErroApp
from app.modulos.agenda import regras
from app.modulos.agenda.regras import ErroDeHorario, Funcionamento, Motivo
from app.modulos.atendimentos import repositorio as atendimentos
from app.modulos.atendimentos.regras import horario_texto
from app.modulos.configuracoes.repositorio import Configuracoes

_MENSAGENS_422: dict[ErroDeHorario, str] = {
    ErroDeHorario.FORA_DA_JANELA: (
        "Esse horário não está mais disponível para agendar. Escolha outro"
    ),
    ErroDeHorario.FORA_DO_FUNCIONAMENTO: "O lava-jato não atende nesse dia ou horário",
}


def funcionamento_de(c: Configuracoes) -> Funcionamento:
    return Funcionamento(
        abertura=c.abertura,
        fechamento=c.fechamento,
        intervalo_min=c.intervalo_min,
        dias_semana=c.dias_semana,
        antecedencia_min=c.antecedencia_min,
        horizonte_dias=c.horizonte_dias,
    )


@dataclass(frozen=True)
class HorarioDaGrade:
    horario: str
    vagas_livres: int


@dataclass(frozen=True)
class Grade:
    data: date
    capacidade: int
    horarios: list[HorarioDaGrade]
    motivo: Motivo | None


def montar_grade(conexao: Conexao, c: Configuracoes, dia: date, agora: datetime) -> Grade:
    """Horários dentro da janela, com as vagas livres (0 = lotado, a tela mostra desabilitado)."""
    f = funcionamento_de(c)
    motivo = regras.motivo_da_data(f, dia, agora, settings.fuso)
    na_janela = regras.horarios_na_janela(f, dia, agora, settings.fuso)
    if motivo is None and not na_janela:
        motivo = Motivo.HORARIOS_DE_HOJE_ACABARAM
    ocupados = atendimentos.ocupados_por_horario(conexao, dia) if na_janela else {}
    horarios = [
        HorarioDaGrade(texto, max(0, c.vagas - ocupados.get(texto, 0)))
        for texto in map(horario_texto, na_janela)
    ]
    return Grade(data=dia, capacidade=c.vagas, horarios=horarios, motivo=motivo)


def reservar_horario(
    conexao: Conexao,
    c: Configuracoes,
    dia: date,
    horario: time,
    agora: datetime,
    *,
    exceto_id: int | None = None,
) -> datetime:
    """Confere funcionamento, janela e capacidade; devolve o início do horário em UTC.

    Precisa rodar dentro de `transacao_imediata`, junto com o INSERT/UPDATE: assim a contagem
    "ocupados < vagas" não muda entre a conferência e a gravação (seção 6.5).
    """
    erro = regras.conferir_horario(funcionamento_de(c), dia, horario, agora, settings.fuso)
    if erro is not None:
        raise ErroApp(422, erro.value, _MENSAGENS_422[erro])
    ocupados = atendimentos.ocupados_no_horario(
        conexao, dia, horario_texto(horario), exceto_id=exceto_id
    )
    if ocupados >= c.vagas:
        raise ErroApp(409, "horario_lotado", "Esse horário acabou de lotar. Escolha outro")
    return regras.inicio_em_utc(dia, horario, settings.fuso)
