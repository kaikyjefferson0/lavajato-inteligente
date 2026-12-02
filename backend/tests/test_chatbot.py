"""Chat do bot (seção 13) e PIX: textos validados na subida, montagem, mensagens do iniciar e do
concluir, retirada no desfazer, balcão (D10), GET /mensagens e a configuração do PIX.

Todo teste usa o relógio fixo (`relogio`): quarta, 10/03/2027, 09:00 em Recife (12:00 UTC).
Serviço 1 = Lavagem simples (R$ 30,00, 30 min). Os textos são os de `TEXTOS_DE_TESTE`.
"""

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import RAIZ_REPOSITORIO, settings
from app.main import criar_app
from app.modulos.configuracoes.pix import cnpj_valido, cpf_valido, normalizar_chave
from app.modulos.mensagens.servico import formatar_reais
from app.modulos.mensagens.textos import ErroMensagensBot, carregar_textos, montar
from tests.conftest import Relogio, entrar

API = "/api/v1"
Consultar = Callable[..., list[sqlite3.Row]]

INICIOU = "Olá, Ana Souza! A lavagem do seu Onix (ABC1D23) foi iniciada e está em andamento."
CONCLUIU = "Lavagem concluída! Seu Onix (ABC1D23) está pronto. Pode vir buscar o veículo."


@pytest.fixture
def pessoas(
    cliente: TestClient, novo_usuario: Callable[..., int], relogio: Relogio
) -> dict[str, int]:
    return {
        "ana": novo_usuario("cliente", email="ana@exemplo.com", nome="Ana Souza"),
        "bia": novo_usuario("cliente", email="bia@exemplo.com", nome="Bia Lima"),
        "operador": novo_usuario("operador", email="operador@exemplo.com"),
        "admin": novo_usuario("admin", email="admin@exemplo.com"),
    }


def como(http: TestClient, quem: str) -> TestClient:
    entrar(http, f"{quem}@exemplo.com")
    return http


def agendar(http: TestClient, placa: str = "ABC1D23", modelo: str = "Onix") -> int:
    resposta = http.post(
        f"{API}/atendimentos",
        json={
            "servico_id": 1,
            "data": "2027-03-10",
            "horario": "09:30",
            "placa": placa,
            "modelo": modelo,
            "avisar_whatsapp": False,
        },
    )
    assert resposta.status_code == 201, resposta.text
    return resposta.json()["id"]


def status(http: TestClient, atendimento_id: int, novo: str) -> Any:
    return http.patch(f"{API}/atendimentos/{atendimento_id}/status", json={"status": novo})


def check_in(http: TestClient, atendimento_id: int) -> None:
    assert status(http, atendimento_id, "aguardando").status_code == 200


def iniciar(http: TestClient) -> Any:
    resposta = http.post(f"{API}/fila/proximo", json={})
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def mensagens_da(http: TestClient, quem: str) -> list[dict[str, Any]]:
    resposta = como(http, quem).get(f"{API}/mensagens")
    assert resposta.status_code == 200, resposta.text
    return resposta.json()["itens"]


def ana_na_fila(http: TestClient) -> int:
    """Ana agenda para 09:30 e o operador faz o check-in. Termina logado como operador."""
    atendimento_id = agendar(como(http, "ana"))
    check_in(como(http, "operador"), atendimento_id)
    return atendimento_id


def cadastrar_pix(http: TestClient, **corpo: Any) -> Any:
    return como(http, "admin").patch(f"{API}/configuracoes", json=corpo)


PIX_CELULAR = {"pix_tipo": "celular", "pix_chave": "(81) 98888-7777", "pix_nome": "Lava Jato Sol"}


# --- Arquivo de textos: validação na subida ------------------------------------------------


def _app_com_textos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, conteudo: object) -> None:
    arquivo = tmp_path / "textos.json"
    texto = conteudo if isinstance(conteudo, str) else json.dumps(conteudo, ensure_ascii=False)
    arquivo.write_text(texto, encoding="utf-8")
    monkeypatch.setattr(settings, "MENSAGENS_BOT", arquivo)
    with TestClient(criar_app()):
        pass


@pytest.mark.parametrize(
    ("conteudo", "trecho"),
    [
        ({"iniciou": "Começou"}, "falta a chave 'concluiu'"),
        (
            {"iniciou": "a", "concluiu": "b", "entrega": "c", "agendado": "d"},
            "chave não usada 'agendado'",
        ),
        (
            {"iniciou": "Oi {cliente}", "concluiu": "b", "entrega": "c"},
            "variável desconhecida {cliente}",
        ),
        (
            {"iniciou": "", "concluiu": "b", "entrega": "c"},
            "'iniciou' precisa ser um texto não vazio",
        ),
        (["iniciou", "concluiu"], "precisa ser um objeto JSON"),
        ('{"iniciou": "a",', "JSON inválido"),
    ],
)
def test_arquivo_errado_impede_a_api_de_subir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, conteudo: object, trecho: str
) -> None:
    with pytest.raises(ErroMensagensBot) as erro:
        _app_com_textos(tmp_path, monkeypatch, conteudo)

    assert trecho in str(erro.value)
    assert "textos.json" in str(erro.value)  # a mensagem diz qual arquivo corrigir


def test_arquivo_que_nao_existe_impede_a_api_de_subir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "MENSAGENS_BOT", tmp_path / "nao-existe.json")

    with pytest.raises(ErroMensagensBot, match="não encontrado"), TestClient(criar_app()):
        pass


def test_chave_solta_no_texto_nao_quebra_a_subida(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _app_com_textos(
        tmp_path,
        monkeypatch,
        {"iniciou": "Oi { e } e {} e {nome", "concluiu": "Pronto :}", "entrega": "Até {"},
    )


def test_o_arquivo_do_repositorio_e_valido_e_tem_so_as_tres_chaves() -> None:
    textos = carregar_textos(RAIZ_REPOSITORIO / "config" / "mensagens-bot.json")

    assert set(textos) == {"iniciou", "concluiu", "entrega"}


def test_arquivo_lido_em_utf8(tmp_path: Path) -> None:
    arquivo = tmp_path / "t.json"
    arquivo.write_bytes(
        json.dumps(
            {"iniciou": "Lavagem começou ✨", "concluiu": "Concluída", "entrega": "Até"}
        ).encode("utf-8")
    )

    assert carregar_textos(arquivo)["iniciou"] == "Lavagem começou ✨"


# --- Montagem ------------------------------------------------------------------------------


def test_montar_troca_so_as_variaveis_permitidas() -> None:
    texto = montar("Oi {nome}, { solto e {outra} e {nome", {"nome": "Ana", "outra": "X"})

    assert texto == "Oi Ana, { solto e {outra} e {nome"


@pytest.mark.parametrize(
    ("modelo", "valores", "esperado"),
    [
        ("Iniciada. {previsao}\n{pix}", {}, "Iniciada."),
        ("Iniciada. {previsao} Obrigado.", {}, "Iniciada. Obrigado."),
        ("A\n{pix}\nB", {}, "A\nB"),
        ("A\n\nB {previsao}", {}, "A\n\nB"),  # a linha em branco do próprio texto fica
        ("Iniciada. {previsao}\n{pix}", {"previsao": "P.", "pix": "X."}, "Iniciada. P.\nX."),
    ],
)
def test_variavel_vazia_nao_deixa_sobra(
    modelo: str, valores: dict[str, str], esperado: str
) -> None:
    assert montar(modelo, valores) == esperado


@pytest.mark.parametrize(
    ("centavos", "texto"),
    [(4000, "R$ 40,00"), (3050, "R$ 30,50"), (5, "R$ 0,05"), (123456, "R$ 1.234,56")],
)
def test_valor_formatado(centavos: int, texto: str) -> None:
    assert formatar_reais(centavos) == texto


# --- Chave PIX: validação por tipo ---------------------------------------------------------


@pytest.mark.parametrize(
    ("tipo", "entrada", "normalizada"),
    [
        ("celular", "(81) 98888-7777", "+5581988887777"),
        ("celular", "+55 81 98888-7777", "+5581988887777"),
        ("email", "  Caixa@LavaJato.com ", "caixa@lavajato.com"),
        ("cpf_cnpj", "529.982.247-25", "52998224725"),
        ("cpf_cnpj", "11.222.333/0001-81", "11222333000181"),
        (
            "aleatoria",
            "123E4567-E89B-12D3-A456-426614174000",
            "123e4567-e89b-12d3-a456-426614174000",
        ),
    ],
)
def test_chave_valida_e_normalizada(tipo: str, entrada: str, normalizada: str) -> None:
    assert normalizar_chave(tipo, entrada) == normalizada


@pytest.mark.parametrize(
    ("tipo", "entrada"),
    [
        ("celular", "3333-4444"),
        ("celular", "(81) 3333-4444"),  # fixo, sem o 9
        ("email", "caixa@lavajato"),
        ("cpf_cnpj", "529.982.247-26"),  # dígito verificador errado
        ("cpf_cnpj", "111.111.111-11"),
        ("cpf_cnpj", "11.222.333/0001-82"),
        ("cpf_cnpj", "1234567"),
        ("aleatoria", "123e4567e89b12d3a456426614174000"),
        ("aleatoria", "não é uuid"),
    ],
)
def test_chave_invalida(tipo: str, entrada: str) -> None:
    with pytest.raises(ValueError):
        normalizar_chave(tipo, entrada)


def test_digitos_verificadores() -> None:
    assert cpf_valido("52998224725") and not cpf_valido("52998224724")
    assert cnpj_valido("11222333000181") and not cnpj_valido("11222333000180")


# --- PATCH /configuracoes com o PIX --------------------------------------------------------


def test_admin_cadastra_o_pix_e_cada_mudanca_vai_para_o_historico(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    resposta = cadastrar_pix(cliente, **PIX_CELULAR)

    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert (corpo["pix_chave"], corpo["pix_tipo"], corpo["pix_nome"]) == (
        "+5581988887777",
        "celular",
        "Lava Jato Sol",
    )
    historico = consultar(
        "SELECT chave, valor_anterior, valor_novo, usuario_id FROM configuracoes_historico "
        "WHERE chave LIKE 'pix_%' ORDER BY chave"
    )
    assert [tuple(h) for h in historico] == [
        ("pix_chave", "", "+5581988887777", pessoas["admin"]),
        ("pix_nome", "", "Lava Jato Sol", pessoas["admin"]),
        ("pix_tipo", "", "celular", pessoas["admin"]),
    ]


@pytest.mark.parametrize(
    ("corpo", "campo"),
    [
        ({"pix_tipo": "celular", "pix_chave": "123", "pix_nome": "Sol"}, "body.pix_chave"),
        ({"pix_tipo": "email", "pix_chave": "x@", "pix_nome": "Sol"}, "body.pix_chave"),
        (
            {"pix_tipo": "cpf_cnpj", "pix_chave": "529.982.247-26", "pix_nome": "Sol"},
            "body.pix_chave",
        ),
        ({"pix_tipo": "aleatoria", "pix_chave": "abc", "pix_nome": "Sol"}, "body.pix_chave"),
        ({"pix_tipo": "boleto", "pix_chave": "x", "pix_nome": "Sol"}, "body.pix_tipo"),
        ({"pix_chave": "+5581988887777", "pix_nome": "Sol"}, "body.pix_tipo"),
        ({"pix_tipo": "celular", "pix_chave": "81988887777"}, "body.pix_nome"),
    ],
)
def test_pix_invalido_da_422_no_campo_certo_e_nao_grava_nada(
    cliente: TestClient,
    pessoas: dict[str, int],
    consultar: Consultar,
    corpo: dict[str, str],
    campo: str,
) -> None:
    resposta = cadastrar_pix(cliente, vagas=3, **corpo)

    assert resposta.status_code == 422
    erro = resposta.json()["erro"]
    assert erro["codigo"] == "dados_invalidos"
    assert campo in [d["campo"] for d in erro["detalhes"]]
    assert consultar("SELECT COUNT(*) AS n FROM configuracoes_historico")[0]["n"] == 0


def test_trocar_so_o_tipo_confere_a_chave_guardada(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    cadastrar_pix(cliente, **PIX_CELULAR)

    resposta = cadastrar_pix(cliente, pix_tipo="email")

    assert resposta.status_code == 422
    assert resposta.json()["erro"]["detalhes"][0]["campo"] == "body.pix_chave"


def test_chave_vazia_tira_o_pix(cliente: TestClient, pessoas: dict[str, int]) -> None:
    cadastrar_pix(cliente, **PIX_CELULAR)

    resposta = cadastrar_pix(cliente, pix_chave="", pix_tipo="", pix_nome="")

    assert resposta.status_code == 200
    assert resposta.json()["pix_chave"] == ""


def test_pix_so_aparece_no_get_do_admin(cliente: TestClient, pessoas: dict[str, int]) -> None:
    cadastrar_pix(cliente, **PIX_CELULAR)

    for quem in ("ana", "operador"):
        corpo = como(cliente, quem).get(f"{API}/configuracoes").json()
        assert not {"pix_chave", "pix_tipo", "pix_nome"} & corpo.keys(), quem
    assert como(cliente, "admin").get(f"{API}/configuracoes").json()["pix_tipo"] == "celular"


def test_operador_nao_muda_o_pix(cliente: TestClient, pessoas: dict[str, int]) -> None:
    resposta = como(cliente, "operador").patch(f"{API}/configuracoes", json=PIX_CELULAR)

    assert resposta.status_code == 403


# --- Mensagens: só no iniciar e no concluir ------------------------------------------------


def test_agendar_e_check_in_nao_geram_mensagem(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    ana_na_fila(cliente)

    assert consultar("SELECT COUNT(*) AS n FROM mensagens_bot")[0]["n"] == 0
    assert mensagens_da(cliente, "ana") == []


def test_iniciar_gera_a_mensagem_sem_previsao_e_sem_pix(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    atendimento_id = ana_na_fila(cliente)

    iniciar(cliente)

    [mensagem] = mensagens_da(cliente, "ana")
    assert mensagem["tipo"] == "iniciou"
    assert mensagem["texto"] == INICIOU  # sem espaço sobrando nem linha em branco
    assert mensagem["atendimento_id"] == atendimento_id
    assert mensagem["pix"] is None
    assert mensagem["criado_em"] == "2027-03-10T12:00:00+00:00"
    [linha] = consultar("SELECT usuario_id, retirada_em FROM mensagens_bot")
    assert (linha["usuario_id"], linha["retirada_em"]) == (pessoas["ana"], None)


def test_iniciar_com_a_previsao_ligada(cliente: TestClient, pessoas: dict[str, int]) -> None:
    assert cadastrar_pix(cliente, previsao_ativa=True).status_code == 200
    ana_na_fila(cliente)

    iniciar(cliente)

    [mensagem] = mensagens_da(cliente, "ana")
    # 09:00 + 30 min da lavagem simples
    assert mensagem["texto"] == f"{INICIOU} Pronto por volta de 09:30."


def test_iniciar_com_o_pix_cadastrado(cliente: TestClient, pessoas: dict[str, int]) -> None:
    cadastrar_pix(cliente, **PIX_CELULAR)
    ana_na_fila(cliente)

    iniciar(cliente)

    [mensagem] = mensagens_da(cliente, "ana")
    assert mensagem["texto"] == (
        f"{INICIOU}\nSe quiser adiantar o pagamento: chave PIX (81) 98888-7777, "
        "em nome de Lava Jato Sol (R$ 30,00)."
    )
    assert mensagem["pix"] == {
        "chave": "+5581988887777",
        "tipo": "celular",
        "nome": "Lava Jato Sol",
    }


def test_trocar_a_chave_depois_nao_muda_a_mensagem_enviada(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    cadastrar_pix(cliente, **PIX_CELULAR)
    ana_na_fila(cliente)
    iniciar(cliente)
    antes = mensagens_da(cliente, "ana")

    cadastrar_pix(cliente, pix_tipo="email", pix_chave="novo@lavajato.com", pix_nome="Outro Dono")

    assert mensagens_da(cliente, "ana") == antes
    assert antes[0]["pix"]["chave"] == "+5581988887777"


def test_concluir_gera_a_segunda_mensagem_em_ordem(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    atendimento_id = ana_na_fila(cliente)
    iniciar(cliente)
    relogio.avancar(30)

    assert status(cliente, atendimento_id, "concluido").status_code == 200

    lista = mensagens_da(cliente, "ana")
    assert [m["tipo"] for m in lista] == ["iniciou", "concluiu"]
    assert lista[1]["texto"] == CONCLUIU


def test_cancelar_nao_gera_mensagem(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    atendimento_id = ana_na_fila(cliente)

    assert status(cliente, atendimento_id, "cancelado").status_code == 200

    assert consultar("SELECT COUNT(*) AS n FROM mensagens_bot")[0]["n"] == 0


def test_balcao_grava_a_mensagem_mas_ela_nao_aparece_para_ninguem(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    como(cliente, "operador").post(
        f"{API}/atendimentos",
        json={"nome": "Caio", "placa": "XYZ9A88", "modelo": "Uno", "servico_id": 1},
    )

    iniciar(cliente)

    [linha] = consultar("SELECT usuario_id, tipo, texto FROM mensagens_bot")
    assert (linha["usuario_id"], linha["tipo"]) == (None, "iniciou")
    assert linha["texto"].startswith("Olá, Caio!")
    assert mensagens_da(cliente, "ana") == []


# --- Desfazer retira a mensagem ------------------------------------------------------------


def test_desfazer_o_iniciar_retira_a_mensagem_sem_apagar(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    atendimento_id = ana_na_fila(cliente)
    iniciar(cliente)

    assert status(cliente, atendimento_id, "aguardando").status_code == 200

    # A retirada continua no chat, sem o texto original nem os dados do PIX.
    [retirada] = mensagens_da(cliente, "ana")
    assert retirada["retirada"] is True
    assert retirada["tipo"] == "iniciou"
    assert (retirada["texto"], retirada["pix"]) == (None, None)
    [linha] = consultar("SELECT tipo, retirada_em FROM mensagens_bot")
    assert (linha["tipo"], linha["retirada_em"]) == ("iniciou", "2027-03-10T12:00:00+00:00")


def test_iniciar_de_novo_depois_de_desfazer_gera_uma_mensagem_nova(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    atendimento_id = ana_na_fila(cliente)
    primeira = (iniciar(cliente), mensagens_da(cliente, "ana"))[1][0]
    status(como(cliente, "operador"), atendimento_id, "aguardando")

    iniciar(cliente)

    retirada, mensagem = mensagens_da(cliente, "ana")
    assert (retirada["id"], retirada["retirada"]) == (primeira["id"], True)
    assert mensagem["tipo"] == "iniciou" and mensagem["retirada"] is False


def test_desfazer_o_concluir_retira_so_a_mensagem_concluiu(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    atendimento_id = ana_na_fila(cliente)
    iniciar(cliente)
    status(cliente, atendimento_id, "concluido")

    assert status(como(cliente, "operador"), atendimento_id, "em_lavagem").status_code == 200

    assert [(m["tipo"], m["retirada"]) for m in mensagens_da(cliente, "ana")] == [
        ("iniciou", False),
        ("concluiu", True),
    ]


# --- GET /mensagens ------------------------------------------------------------------------


def test_cliente_so_ve_o_proprio_chat(cliente: TestClient, pessoas: dict[str, int]) -> None:
    ana_na_fila(cliente)
    iniciar(cliente)

    assert mensagens_da(cliente, "bia") == []
    assert len(mensagens_da(cliente, "ana")) == 1


def test_mensagens_e_so_do_cliente(cliente: TestClient, pessoas: dict[str, int]) -> None:
    for quem in ("operador", "admin"):
        assert como(cliente, quem).get(f"{API}/mensagens").status_code == 403, quem
