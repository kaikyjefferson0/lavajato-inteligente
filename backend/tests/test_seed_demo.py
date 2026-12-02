"""scripts/seed_demo.py: o banco de demonstração e as recusas."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import SecretStr

from app.core.config import settings
from scripts.seed_demo import main, motivo_para_recusar, semear

# O seed ainda grava num arquivo SQLite; a versão para o PostgreSQL vem no commit seguinte.
pytestmark = pytest.mark.skip(reason="seed ainda no SQLite: convertido no próximo commit")

# Uma quarta-feira às 15:00 de Recife: o dia de hoje do seed cabe no horário de funcionamento.
AGORA = datetime(2027, 3, 10, 15, 0, tzinfo=ZoneInfo("America/Recife")).astimezone(UTC)


def _linhas(caminho: Path, sql: str) -> list[tuple[object, ...]]:
    con = sqlite3.connect(caminho)
    try:
        return [tuple(linha) for linha in con.execute(sql)]
    finally:
        con.close()


def test_cria_o_dia_de_hoje_e_o_historico(tmp_path: Path) -> None:
    banco = tmp_path / "demo.db"
    resultado = semear(banco, agora=AGORA)

    status = dict(_linhas(banco, "SELECT status, count(*) FROM atendimentos GROUP BY status"))
    assert status.pop("entregue") > 150  # cerca de 4 semanas de entregas, mais as de hoje
    assert status == {"agendado": 1, "aguardando": 4, "em_lavagem": 2, "concluido": 1}
    # Na fila, clientes novos e antigos.
    novos = _linhas(banco, "SELECT cliente_novo FROM atendimentos WHERE status = 'aguardando'")
    assert sorted(n for (n,) in novos) == [0, 0, 1, 1]
    # As 4 formas de pagamento e os 3 tipos de lavagem aparecem nas entregas.
    assert (
        len(
            _linhas(
                banco, "SELECT DISTINCT forma_pagamento FROM atendimentos WHERE status = 'entregue'"
            )
        )
        == 4
    )
    assert len(_linhas(banco, "SELECT DISTINCT servico_id FROM atendimentos")) == 3
    # O dia de hoje passou pelas rotas: mensagens do bot e avisos do WhatsApp só no console.
    assert _linhas(banco, "SELECT count(*) FROM mensagens_bot WHERE tipo = 'iniciou'")[0][0] >= 7
    avisos = {s for (s,) in _linhas(banco, "SELECT DISTINCT status FROM notificacoes")}
    assert avisos <= {"registrada", "ignorada"}
    assert resultado["token_marina"]


def test_so_dados_ficticios(tmp_path: Path) -> None:
    banco = tmp_path / "demo.db"
    semear(banco, agora=AGORA)
    emails = [e for (e,) in _linhas(banco, "SELECT email FROM usuarios")]
    assert emails and all(e.endswith("@exemplo.com") for e in emails)
    celulares = _linhas(
        banco,
        "SELECT celular FROM usuarios WHERE celular IS NOT NULL "
        "UNION SELECT celular FROM atendimentos WHERE celular IS NOT NULL",
    )
    assert celulares and all(c.startswith("+55819000000") for (c,) in celulares)


def test_gera_sempre_os_mesmos_dados(tmp_path: Path) -> None:
    sql = (
        "SELECT nome_cliente, placa, servico_id, preco_centavos, status, forma_pagamento, "
        "chegada_em, iniciado_em, concluido_em, entregue_em FROM atendimentos ORDER BY id"
    )
    semear(tmp_path / "a.db", agora=AGORA)
    semear(tmp_path / "b.db", agora=AGORA)
    assert _linhas(tmp_path / "a.db", sql) == _linhas(tmp_path / "b.db", sql)


def test_recusa_banco_que_ja_existe(tmp_path: Path) -> None:
    banco = tmp_path / "demo.db"
    banco.write_bytes(b"")
    assert main([str(banco)]) == 2
    assert banco.read_bytes() == b""  # nada mexido


@pytest.mark.parametrize(
    ("ajuste", "trecho"),
    [
        ({"AMBIENTE": "producao"}, "nunca roda em produção"),
        (
            {"TURSO_DATABASE_URL": "libsql://exemplo.turso.io", "TURSO_AUTH_TOKEN": SecretStr("x")},
            "Turso",
        ),
        ({"WHATSAPP_ATIVO": True}, "pessoas reais"),
    ],
)
def test_recusas_de_ambiente(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ajuste: dict[str, object],
    trecho: str,
) -> None:
    for nome, valor in ajuste.items():
        monkeypatch.setattr(settings, nome, valor)
    banco = tmp_path / "demo.db"
    assert trecho in (motivo_para_recusar(banco, settings) or "")
    assert main([str(banco)]) == 2
    assert trecho in capsys.readouterr().err
    assert not banco.exists()  # a recusa não cria nada
