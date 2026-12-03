"""scripts/reiniciar_demo.py: a demonstração publicada, recriada no banco que já existe."""

import secrets
from collections.abc import Iterator
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings, settings
from app.core.relogio import agora
from app.main import criar_app
from scripts.reiniciar_demo import main, motivo_para_recusar, reiniciar
from tests.conftest import apagar_banco, conectar_banco, criar_banco

# Uma quarta-feira às 03:00 de Recife: a hora do reinício agendado.
AGORA = datetime(2027, 3, 10, 3, 0, tzinfo=ZoneInfo("America/Recife")).astimezone(UTC)
SENHA = "Vitrine2027demo"
NEON = "postgresql://u:s@ep-exemplo-123456.us-east-1.aws.neon.tech/neondb?sslmode=require"
PUBLICAS = ("admin@demo.invalid", "operador@demo.invalid", "cliente@demo.invalid")


@pytest.fixture
def banco_demo() -> Iterator[str]:
    """Um banco local vazio, como o Neon antes do primeiro deploy."""
    nome = f"lavajato_demo_{secrets.token_hex(4)}"
    url = criar_banco(nome)
    yield url
    apagar_banco(nome)


def _config(url: str, **ajustes: object) -> Settings:
    valores: dict[str, object] = {
        "DATABASE_URL": SecretStr(url),
        "DEMO": True,
        "SENHA_DEMO_PUBLICA": SecretStr(SENHA),
        "WHATSAPP_ATIVO": False,
    }
    return settings.model_copy(update={**valores, **ajustes})


def _linhas(url: str, consulta: str) -> list[tuple[object, ...]]:
    with conectar_banco(url, autocommit=True) as con:
        return [tuple(linha.values()) for linha in con.execute(consulta).fetchall()]


def _status(url: str) -> dict[object, object]:
    return dict(_linhas(url, "SELECT status, count(*) FROM atendimentos GROUP BY status"))


def test_recria_a_cena_do_dia_com_as_contas_publicas(banco_demo: str) -> None:
    resultado = reiniciar(_config(banco_demo), permitir_remoto=False, agora=AGORA)

    status = _status(banco_demo)
    assert status.pop("entregue") > 150  # ~4 semanas de histórico, mais a de hoje
    assert status == {"aguardando": 6, "concluido": 1, "agendado": 2}
    novos = _linhas(banco_demo, "SELECT cliente_novo FROM atendimentos WHERE status='aguardando'")
    assert {n for (n,) in novos} == {True, False}  # a prioridade tem o que mostrar
    assert resultado["token_cliente"]
    # Todos os e-mails são da demonstração; nada do seed local.
    emails = {e for (e,) in _linhas(banco_demo, "SELECT email FROM usuarios")}
    assert set(PUBLICAS) <= emails
    assert all(str(e).endswith("@demo.invalid") for e in emails)
    papeis = dict(
        _linhas(banco_demo, f"SELECT email, papel FROM usuarios WHERE email IN {PUBLICAS}")
    )
    assert papeis == {
        "admin@demo.invalid": "admin",
        "operador@demo.invalid": "operador",
        "cliente@demo.invalid": "cliente",
    }
    # A cliente pública é antiga (tem entregas) e não tem pedido em aberto: pode agendar.
    pedidos = _linhas(
        banco_demo,
        "SELECT a.status FROM atendimentos a JOIN usuarios u ON u.id = a.usuario_id "
        "WHERE u.email = 'cliente@demo.invalid'",
    )
    assert pedidos
    assert {s for (s,) in pedidos} == {"entregue"}
    # Nenhum aviso real do WhatsApp.
    avisos = {s for (s,) in _linhas(banco_demo, "SELECT DISTINCT status FROM notificacoes")}
    assert avisos <= {"registrada", "ignorada"}


def test_so_as_contas_publicas_entram_com_a_senha_da_demo(
    banco_demo: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    reiniciar(_config(banco_demo), permitir_remoto=False, agora=AGORA)
    monkeypatch.setattr(settings, "DATABASE_URL", SecretStr(banco_demo))

    with TestClient(criar_app()) as http:
        for email in PUBLICAS:
            resposta = http.post("/api/v1/sessoes", json={"email": email, "senha": SENHA})
            assert resposta.status_code == 201, email
        outra = {"email": "aline@demo.invalid", "senha": SENHA}
        assert http.post("/api/v1/sessoes", json=outra).status_code == 401


def test_a_cliente_publica_consegue_agendar(
    banco_demo: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    reiniciar(_config(banco_demo), permitir_remoto=False, agora=AGORA)
    monkeypatch.setattr(settings, "DATABASE_URL", SecretStr(banco_demo))
    app = criar_app()
    app.dependency_overrides[agora] = lambda: AGORA

    with TestClient(app) as http:
        login = {"email": "cliente@demo.invalid", "senha": SENHA}
        assert http.post("/api/v1/sessoes", json=login).status_code == 201
        pedidos = http.get("/api/v1/atendimentos").json()["itens"]
        assert pedidos
        assert {p["status"] for p in pedidos} == {"entregue"}
        # Quinta-feira, dia útil seguinte ao reinício: a grade tem horário livre.
        grade = http.get("/api/v1/horarios-disponiveis", params={"data": "2027-03-11"}).json()
        assert grade["motivo"] is None
        livres = [h for h in grade["horarios"] if h["vagas_livres"] > 0]
        assert livres
        servico = http.get("/api/v1/servicos").json()["itens"][0]
        corpo = {
            "servico_id": servico["id"],
            "data": "2027-03-11",
            "horario": livres[0]["horario"],
            "placa": "PGA2F19",
            "modelo": "Argo",
            "avisar_whatsapp": False,
        }
        assert http.post("/api/v1/atendimentos", json=corpo).status_code == 201


def test_reiniciar_de_novo_apaga_o_que_mudou(banco_demo: str) -> None:
    config = _config(banco_demo)
    reiniciar(config, permitir_remoto=False, agora=AGORA)
    consulta = "SELECT nome_cliente, placa, status FROM atendimentos ORDER BY id"
    antes = _linhas(banco_demo, consulta)
    with conectar_banco(banco_demo, autocommit=True) as con:
        con.execute("UPDATE atendimentos SET status = 'cancelado' WHERE status = 'aguardando'")
        con.execute("UPDATE configuracoes SET valor = '5' WHERE chave = 'vagas'")

    reiniciar(config, permitir_remoto=False, agora=AGORA)

    assert _linhas(banco_demo, consulta) == antes
    assert _linhas(banco_demo, "SELECT valor FROM configuracoes WHERE chave = 'vagas'") == [("2",)]
    assert _linhas(banco_demo, "SELECT count(*) FROM sessoes") == [(0,)]


@pytest.mark.parametrize(
    ("ajustes", "remoto", "trecho"),
    [
        ({"DEMO": False}, True, "DEMO não é true"),
        ({"SENHA_DEMO_PUBLICA": None}, True, "Defina SENHA_DEMO_PUBLICA"),
        ({"SENHA_DEMO_PUBLICA": SecretStr("semnumero")}, True, "letra e um número"),
        ({"WHATSAPP_ATIVO": True}, True, "pessoas reais"),
        ({"DATABASE_URL": SecretStr(NEON)}, False, "--permitir-remoto"),
    ],
)
def test_recusas(ajustes: dict[str, object], remoto: bool, trecho: str) -> None:
    config = _config(NEON if remoto else "postgresql://x@127.0.0.1/x", **ajustes)

    assert trecho in (motivo_para_recusar(config, permitir_remoto=remoto) or "")
    with pytest.raises(ValueError, match=trecho.replace("-", "\\-")):
        reiniciar(config, permitir_remoto=remoto)


def test_neon_com_permitir_remoto_passa_das_recusas() -> None:
    assert motivo_para_recusar(_config(NEON), permitir_remoto=True) is None


def test_main_sem_demo_recusa_sem_conectar(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(settings, "DEMO", False)
    monkeypatch.setattr(settings, "DATABASE_URL", SecretStr(NEON))

    assert main(["--permitir-remoto"]) == 2
    assert "DEMO não é true" in capsys.readouterr().err
