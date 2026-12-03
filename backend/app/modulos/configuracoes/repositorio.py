"""Tabela `configuracoes` (chave/valor em TEXT): leitura convertida e validada, e escrita com
histórico.

Na leitura, um valor fora da faixa no banco cai no padrão da tabela 9.2 e vai para o log, em vez
de derrubar a agenda. Na escrita, cada chave alterada grava uma linha em
`configuracoes_historico` (anterior, novo, quem, quando e o motivo, quando foi o sistema); quem
chama abre a transação, então o valor e o histórico entram juntos.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, time

from app.core.banco import Conexao
from app.core.esquema import CONFIGURACOES_PADRAO, CONFIGURACOES_PIX, WHATSAPP_AVISOS_PADRAO
from app.modulos.autenticacao.repositorio import iso
from app.modulos.configuracoes.pix import Pix, normalizar_chave

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Configuracoes:
    vagas: int
    prioridade_n: int
    tolerancia_min: int
    previsao_ativa: bool
    abertura: time
    fechamento: time
    intervalo_min: int
    dias_semana: frozenset[int]  # ISO: 1 = segunda ... 7 = domingo
    antecedencia_min: int
    horizonte_dias: int
    whatsapp_avisos: tuple[str, ...]


_FAIXAS: dict[str, tuple[int, int]] = {
    "vagas": (1, 20),
    "prioridade_n": (1, 10),
    "tolerancia_min": (0, 120),
    "intervalo_min": (10, 120),
    "antecedencia_min": (0, 1440),
    "horizonte_dias": (1, 365),
}

_TIPOS_DE_AVISO = frozenset({"agendado", "check_in", "iniciou", "concluiu", "entrega"})

# Os padrões da leitura: os da v4, com os avisos por WhatsApp da v10.
_PADROES: dict[str, str] = {**CONFIGURACOES_PADRAO, "whatsapp_avisos": WHATSAPP_AVISOS_PADRAO}


def _inteiro(chave: str, texto: str) -> int:
    minimo, maximo = _FAIXAS[chave]
    valor = int(texto)
    if not minimo <= valor <= maximo:
        raise ValueError(f"{valor} fora de {minimo} a {maximo}")
    return valor


def _hora(texto: str) -> time:
    return time.fromisoformat(texto)


def _dias(texto: str) -> frozenset[int]:
    dias = frozenset(int(parte) for parte in texto.split(",") if parte.strip())
    if not dias <= set(range(1, 8)):
        raise ValueError("dia fora de 1 a 7")
    return dias


def _avisos(texto: str) -> tuple[str, ...]:
    avisos = tuple(parte.strip() for parte in texto.split(",") if parte.strip())
    if not set(avisos) <= _TIPOS_DE_AVISO:
        raise ValueError("tipo de aviso desconhecido")
    return avisos


def _converter(chave: str, texto: str) -> object:
    if chave in _FAIXAS:
        return _inteiro(chave, texto)
    if chave in ("abertura", "fechamento"):
        return _hora(texto)
    if chave == "dias_semana":
        return _dias(texto)
    if chave == "previsao_ativa":
        if texto not in ("0", "1"):
            raise ValueError("use 0 ou 1")
        return texto == "1"
    if chave == "whatsapp_avisos":
        return _avisos(texto)
    raise KeyError(chave)


def ler_configuracoes(conexao: Conexao) -> Configuracoes:
    linhas = conexao.execute("SELECT chave, valor FROM configuracoes").fetchall()
    guardados = {linha["chave"]: linha["valor"] for linha in linhas}
    valores: dict[str, object] = {}
    for chave, padrao in _PADROES.items():
        texto = guardados.get(chave, padrao)
        try:
            valores[chave] = _converter(chave, texto)
        except ValueError, KeyError:
            logger.warning("Configuração %s inválida (%r); usando %r", chave, texto, padrao)
            valores[chave] = _converter(chave, padrao)
    configuracoes = Configuracoes(**valores)  # type: ignore[arg-type]
    if configuracoes.fechamento <= configuracoes.abertura:
        logger.warning("Fechamento antes da abertura; usando o horário padrão")
        configuracoes = Configuracoes(
            **{
                **valores,
                "abertura": _hora(CONFIGURACOES_PADRAO["abertura"]),
                "fechamento": _hora(CONFIGURACOES_PADRAO["fechamento"]),
            }  # type: ignore[arg-type]
        )
    return configuracoes


def gravar(
    conexao: Conexao,
    chave: str,
    valor: str,
    *,
    usuario_id: int | None,
    agora: datetime,
    motivo: str | None = None,
) -> bool:
    """Grava `valor` em `chave` e o histórico. Devolve False (e não grava nada) se não mudou."""
    linha = conexao.execute("SELECT valor FROM configuracoes WHERE chave = %s", (chave,)).fetchone()
    anterior = linha["valor"] if linha is not None else None
    if anterior == valor:
        return False
    conexao.execute(
        "INSERT INTO configuracoes (chave, valor, atualizado_em, atualizado_por_id) "
        "VALUES (%s, %s, %s, %s) ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor, "
        "atualizado_em = excluded.atualizado_em, atualizado_por_id = excluded.atualizado_por_id",
        (chave, valor, iso(agora), usuario_id),
    )
    conexao.execute(
        "INSERT INTO configuracoes_historico "
        "(chave, valor_anterior, valor_novo, alterado_em, usuario_id, motivo) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (chave, anterior, valor, iso(agora), usuario_id, motivo),
    )
    return True


def ler_pix(conexao: Conexao) -> Pix | None:
    """A chave PIX cadastrada pelo admin, ou None (falta chave, tipo ou nome, ou está inválida)."""
    linhas = conexao.execute(
        "SELECT chave, valor FROM configuracoes "
        "WHERE chave IN ('pix_chave', 'pix_tipo', 'pix_nome')"
    ).fetchall()
    valores = {linha["chave"]: linha["valor"] for linha in linhas}
    chave, tipo, nome = (valores.get(c, "") for c in CONFIGURACOES_PIX)
    if not (chave and tipo and nome):
        return None
    try:
        return Pix(chave=normalizar_chave(tipo, chave), tipo=tipo, nome=nome)  # type: ignore[arg-type]
    except ValueError:
        logger.warning("Chave PIX inválida no banco (%s); a mensagem sai sem o PIX", tipo)
        return None
