"""scripts/seed_demo.py: o banco de demonstração (PostgreSQL) e as recusas."""

import secrets
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from pydantic import SecretStr

from app.core.config import settings
from scripts.seed_demo import main, motivo_para_recusar, semear
from tests.conftest import apagar_banco, conectar_banco
from tests.servidor_de_teste import NOME_BANCO_TESTE, url_do_banco

# Uma quarta-feira às 15:00 de Recife: o dia de hoje do seed cabe no horário de funcionamento.
AGORA = datetime(2027, 3, 10, 15, 0, tzinfo=ZoneInfo("America/Recife")).astimezone(UTC)
NEON = "postgresql://u:s@ep-exemplo-123456.us-east-1.aws.neon.tech/neondb?sslmode=require"


@pytest.fixture
def novo_nome() -> Iterator[Callable[[], str]]:
    """Nomes de banco únicos para o seed; os bancos criados são apagados no fim."""
    criados: list[str] = []

    def _novo() -> str:
        criados.append(f"lavajato_seed_{secrets.token_hex(4)}")
        return criados[-1]

    yield _novo
    for nome in criados:
        apagar_banco(nome)


def _linhas(nome: str, consulta: str) -> list[tuple[object, ...]]:
    with conectar_banco(url_do_banco(nome), autocommit=True) as con:
        return [tuple(linha.values()) for linha in con.execute(consulta).fetchall()]


def _existe(nome: str) -> bool:
    with conectar_banco(url_do_banco(NOME_BANCO_TESTE), autocommit=True) as con:
        return bool(con.execute("SELECT 1 FROM pg_database WHERE datname = %s", (nome,)).fetchall())


def test_cria_o_dia_de_hoje_e_o_historico(novo_nome: Callable[[], str]) -> None:
    banco = novo_nome()
    resultado = semear(banco, agora=AGORA)

    status = dict(_linhas(banco, "SELECT status, count(*) FROM atendimentos GROUP BY status"))
    assert status.pop("entregue") > 150  # cerca de 4 semanas de entregas, mais as de hoje
    assert status == {"agendado": 1, "aguardando": 4, "em_lavagem": 2, "concluido": 1}
    # Na fila, clientes novos e antigos.
    novos = _linhas(banco, "SELECT cliente_novo FROM atendimentos WHERE status = 'aguardando'")
    assert sorted(n for (n,) in novos) == [False, False, True, True]
    # As 4 formas de pagamento e os 3 tipos de lavagem aparecem nas entregas.
    formas = _linhas(
        banco, "SELECT DISTINCT forma_pagamento FROM atendimentos WHERE status = 'entregue'"
    )
    assert len(formas) == 4
    assert len(_linhas(banco, "SELECT DISTINCT servico_id FROM atendimentos")) == 3
    # O dia de hoje passou pelas rotas: mensagens do bot e avisos do WhatsApp só no console.
    assert _linhas(banco, "SELECT count(*) FROM mensagens_bot WHERE tipo = 'iniciou'")[0][0] >= 7
    avisos = {s for (s,) in _linhas(banco, "SELECT DISTINCT status FROM notificacoes")}
    assert avisos == {"registrada", "ignorada"}
    assert resultado["token_marina"]


def test_historico_de_configuracoes_e_de_avisos(novo_nome: Callable[[], str]) -> None:
    """A aba Histórico abre com conteúdo: ajustes do dono em dias diferentes e os avisos das
    entregas passadas. No fim, a configuração é a de hoje (a cena do dia não muda)."""
    banco = novo_nome()
    semear(banco, agora=AGORA)

    dias = _linhas(
        banco,
        "SELECT count(DISTINCT alterado_em::date) FROM configuracoes_historico",
    )[0][0]
    assert dias >= 6
    chaves = {c for (c,) in _linhas(banco, "SELECT DISTINCT chave FROM configuracoes_historico")}
    assert {"vagas", "prioridade_n", "whatsapp_avisos", "pix_chave"} <= chaves
    assert _linhas(banco, "SELECT count(*) FROM servicos_historico")[0][0] == 2
    atuais = dict(
        _linhas(
            banco,
            "SELECT chave, valor FROM configuracoes "
            "WHERE chave IN ('vagas', 'prioridade_n', 'whatsapp_avisos')",
        )
    )
    assert atuais == {"vagas": "2", "prioridade_n": "2", "whatsapp_avisos": "iniciou,concluiu"}

    # Cada entrega passada tem os avisos de início e de pronto, registrados ou ignorados.
    passados = _linhas(
        banco,
        "SELECT n.status, n.erro_codigo, count(*) FROM notificacoes n "
        "JOIN atendimentos a ON a.id = n.atendimento_id "
        "WHERE a.data_agendada < (SELECT max(data_agendada) FROM atendimentos "
        "WHERE status = 'em_lavagem') GROUP BY 1, 2",
    )
    por_status = {(status, motivo): n for status, motivo, n in passados}
    assert por_status[("registrada", None)] > 50
    assert por_status[("ignorada", "sem_consentimento")] > 10


def test_banco_criado_com_o_locale_do_neon(novo_nome: Callable[[], str]) -> None:
    banco = novo_nome()
    semear(banco, agora=AGORA)

    assert _linhas(
        banco,
        "SELECT datlocprovider, datcollate FROM pg_database WHERE datname = current_database()",
    ) == [("b", "C.UTF-8")]


def test_so_dados_ficticios(novo_nome: Callable[[], str]) -> None:
    banco = novo_nome()
    semear(banco, agora=AGORA)
    emails = [e for (e,) in _linhas(banco, "SELECT email FROM usuarios")]
    assert emails and all(str(e).endswith("@exemplo.com") for e in emails)
    celulares = _linhas(
        banco,
        "SELECT celular FROM usuarios WHERE celular IS NOT NULL "
        "UNION SELECT celular FROM atendimentos WHERE celular IS NOT NULL",
    )
    assert celulares and all(str(c).startswith("+55819000000") for (c,) in celulares)


def test_gera_sempre_os_mesmos_dados(novo_nome: Callable[[], str]) -> None:
    consulta = (
        "SELECT nome_cliente, placa, servico_id, preco_centavos, status, forma_pagamento, "
        "chegada_em, iniciado_em, concluido_em, entregue_em FROM atendimentos ORDER BY id"
    )
    a, b = novo_nome(), novo_nome()
    semear(a, agora=AGORA)
    semear(b, agora=AGORA)
    assert _linhas(a, consulta) == _linhas(b, consulta)


def test_recusa_banco_que_ja_existe(capsys: pytest.CaptureFixture[str]) -> None:
    """O banco desta execução de testes já existe: o seed não mexe nele."""
    antes = _linhas(NOME_BANCO_TESTE, "SELECT count(*) FROM servicos")

    assert main([NOME_BANCO_TESTE]) == 2
    assert "já existe" in capsys.readouterr().err
    assert _linhas(NOME_BANCO_TESTE, "SELECT count(*) FROM servicos") == antes


@pytest.mark.parametrize(
    ("ajuste", "trecho"),
    [
        ({"AMBIENTE": "producao"}, "nunca roda em produção"),
        ({"DATABASE_URL": SecretStr(NEON)}, "não é um servidor local"),
        ({"WHATSAPP_ATIVO": True}, "pessoas reais"),
    ],
)
def test_recusas_de_ambiente(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    novo_nome: Callable[[], str],
    ajuste: dict[str, object],
    trecho: str,
) -> None:
    for nome, valor in ajuste.items():
        monkeypatch.setattr(settings, nome, valor)
    banco = novo_nome()
    assert trecho in (motivo_para_recusar(banco, settings) or "")
    assert main([banco]) == 2
    assert trecho in capsys.readouterr().err
    monkeypatch.undo()
    assert not _existe(banco)  # a recusa não cria nada


@pytest.mark.parametrize("nome", ["Lavajato", "demo;drop", "1demo", "lava-jato", ""])
def test_recusa_nome_de_banco_invalido(nome: str) -> None:
    assert "nome de banco válido" in (motivo_para_recusar(nome, settings) or "")


def test_falha_no_meio_apaga_o_banco_criado(
    monkeypatch: pytest.MonkeyPatch, novo_nome: Callable[[], str]
) -> None:
    import scripts.seed_demo as seed

    def quebrar(*_: object) -> None:
        raise RuntimeError("falhou no meio")

    monkeypatch.setattr(seed, "gerar_historico", quebrar)
    banco = novo_nome()

    with pytest.raises(RuntimeError, match="falhou no meio"):
        semear(banco, agora=AGORA)
    assert not _existe(banco)
