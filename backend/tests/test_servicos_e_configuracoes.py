"""GET /servicos e GET /configuracoes (a escrita está em test_tempo_previsto.py)."""

import sqlite3
from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import TEXTOS_DE_TESTE, entrar


def test_servicos_ativos_em_ordem(
    cliente: TestClient, novo_usuario: Callable[..., int], banco_temporario: Path
) -> None:
    con = sqlite3.connect(banco_temporario)
    with con:
        con.execute("UPDATE servicos SET ativo = 0 WHERE id = 2")
    con.close()
    novo_usuario("cliente")
    entrar(cliente, "cliente@exemplo.com")

    itens = cliente.get("/api/v1/servicos", params={"incluir_inativos": "true"}).json()["itens"]

    assert [s["nome"] for s in itens] == ["Lavagem simples", "Lavagem completa com cera"]
    assert itens[0] == {
        "id": 1,
        "nome": "Lavagem simples",
        "descricao": "Lavagem externa com secagem",
        "preco_centavos": 3000,
        "duracao_min": 30,
        "ativo": True,
        "ordem": 1,
    }


def test_so_o_admin_ve_os_inativos(
    cliente: TestClient, novo_usuario: Callable[..., int], banco_temporario: Path
) -> None:
    con = sqlite3.connect(banco_temporario)
    with con:
        con.execute("UPDATE servicos SET ativo = 0 WHERE id = 2")
    con.close()
    novo_usuario("admin")
    entrar(cliente, "admin@exemplo.com")

    assert len(cliente.get("/api/v1/servicos").json()["itens"]) == 2
    todos = cliente.get("/api/v1/servicos", params={"incluir_inativos": "true"}).json()["itens"]
    assert len(todos) == 3


def test_configuracoes_recortadas_pelo_papel(
    cliente: TestClient, novo_usuario: Callable[..., int]
) -> None:
    for papel in ("cliente", "operador", "admin"):
        novo_usuario(papel)

    entrar(cliente, "cliente@exemplo.com")
    do_cliente = cliente.get("/api/v1/configuracoes").json()
    entrar(cliente, "operador@exemplo.com")
    do_operador = cliente.get("/api/v1/configuracoes").json()
    entrar(cliente, "admin@exemplo.com")
    do_admin = cliente.get("/api/v1/configuracoes").json()

    assert do_cliente == {
        "vagas": 2,
        "tolerancia_min": 15,
        "previsao_ativa": False,
        "abertura": "08:00",
        "fechamento": "18:00",
        "intervalo_min": 30,
        "dias_semana": [1, 2, 3, 4, 5, 6],
        "antecedencia_min": 30,
        "horizonte_dias": 30,
    }
    assert do_operador == do_cliente | {"prioridade_n": 2}
    assert do_admin == do_operador | {
        "whatsapp_avisos": ["iniciou", "concluiu"],
        "whatsapp_modo": "console",
        "pendencias_previsao": [],
        # PIX (seção 13): só o admin lê; vazio até ser cadastrado
        "pix_chave": "",
        "pix_tipo": "",
        "pix_nome": "",
        # a prévia do PIX mostra a mensagem de início inteira (o texto fixo dos testes)
        "modelo_iniciou": TEXTOS_DE_TESTE["iniciou"],
    }


def test_configuracao_invalida_no_banco_cai_no_padrao(
    cliente: TestClient, novo_usuario: Callable[..., int], configurar: Callable[..., None]
) -> None:
    configurar(vagas="0", dias_semana="1,9", abertura="19:00")
    novo_usuario("cliente")
    entrar(cliente, "cliente@exemplo.com")

    corpo = cliente.get("/api/v1/configuracoes").json()

    assert (corpo["vagas"], corpo["dias_semana"]) == (2, [1, 2, 3, 4, 5, 6])
    assert (corpo["abertura"], corpo["fechamento"]) == ("08:00", "18:00")


def test_exigem_sessao(cliente: TestClient) -> None:
    assert cliente.get("/api/v1/servicos").status_code == 401
    assert cliente.get("/api/v1/configuracoes").status_code == 401
