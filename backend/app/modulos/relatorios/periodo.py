"""Período do relatório (seção 10.3): função pura, sem banco e sem relógio.

Os dias são os de America/Recife; o banco guarda UTC. O intervalo vai de `de` 00:00 até `ate + 1`
00:00 em Recife, convertido para UTC (semiaberto: a meia-noite seguinte já é do outro dia).
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MAXIMO_DE_DIAS = 31


def problema_do_periodo(de: date, ate: date) -> dict[str, str] | None:
    """O erro do período no formato de `detalhes` do 422, ou None se ele vale."""
    if de > ate:
        return {
            "campo": "query.ate",
            "mensagem": "A data final precisa ser igual ou depois da inicial",
        }
    if (ate - de).days + 1 > MAXIMO_DE_DIAS:
        return {
            "campo": "query.ate",
            "mensagem": f"Escolha um período de até {MAXIMO_DE_DIAS} dias",
        }
    return None


def dias_do_periodo(de: date, ate: date) -> list[date]:
    """Todos os dias de `de` a `ate`, inclusive (a série do gráfico tem também os dias vazios)."""
    return [de + timedelta(days=i) for i in range((ate - de).days + 1)]


def intervalo_em_utc(de: date, ate: date, fuso: ZoneInfo) -> tuple[datetime, datetime]:
    """[de 00:00, ate+1 00:00) de `fuso`, em UTC."""
    inicio = datetime.combine(de, time(0, 0), tzinfo=fuso).astimezone(UTC)
    fim = datetime.combine(ate + timedelta(days=1), time(0, 0), tzinfo=fuso).astimezone(UTC)
    return inicio, fim


def completar_periodo(de: date | None, ate: date | None, hoje: date) -> tuple[date, date]:
    """Sem nenhum, hoje; com um só, aquele dia (as mesmas regras do relatório e do histórico)."""
    if de is None and ate is None:
        return hoje, hoje
    return (de or ate or hoje), (ate or de or hoje)
