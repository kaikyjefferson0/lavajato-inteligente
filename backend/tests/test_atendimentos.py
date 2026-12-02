"""Agendamento, balcão, remarcação, transições, check-in e o "não compareceu".

Todo teste usa o relógio fixo (`relogio`): quarta, 10/03/2027, 09:00 em Recife.
"""

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.modulos.atendimentos import repositorio
from app.modulos.atendimentos.regras import normalizar_placa
from app.modulos.atendimentos.transicoes import TRANSICOES, Veredito, avaliar
from tests.conftest import Linha, Relogio, conectar_banco, entrar

API = "/api/v1/atendimentos"
Consultar = Callable[..., list[Linha]]

AMANHA = "2027-03-11"


def agendamento(**mudancas: Any) -> dict[str, Any]:
    corpo: dict[str, Any] = {
        "servico_id": 1,
        "data": AMANHA,
        "horario": "10:00",
        "placa": "abc-1d23",
        "modelo": "Gol",
    }
    corpo.update(mudancas)
    return corpo


def balcao(**mudancas: Any) -> dict[str, Any]:
    corpo: dict[str, Any] = {
        "nome": "Carlos Balcão",
        "placa": "XYZ9876",
        "modelo": "Uno",
        "servico_id": 2,
    }
    corpo.update(mudancas)
    return corpo


@pytest.fixture
def pessoas(
    cliente: TestClient, novo_usuario: Callable[..., int], relogio: Relogio
) -> dict[str, int]:
    """Ana e Bia (clientes), Otávio (operador) e Adm (admin). Ninguém logado ainda."""
    return {
        "ana": novo_usuario("cliente", email="ana@exemplo.com", nome="Ana Souza"),
        "bia": novo_usuario("cliente", email="bia@exemplo.com", nome="Bia Lima"),
        "operador": novo_usuario("operador", email="operador@exemplo.com"),
        "admin": novo_usuario("admin", email="admin@exemplo.com"),
    }


def como(http: TestClient, quem: str) -> TestClient:
    entrar(http, f"{quem}@exemplo.com")
    return http


def agendar(http: TestClient, **mudancas: Any) -> dict[str, Any]:
    resposta = http.post(API, json=agendamento(**mudancas))
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def status(http: TestClient, atendimento_id: int, novo: str, **extra: Any) -> Any:
    return http.patch(f"{API}/{atendimento_id}/status", json={"status": novo, **extra})


def erro(resposta: Any) -> str:
    return resposta.json()["erro"]["codigo"]


def eventos(consultar: Consultar, atendimento_id: int) -> list[Linha]:
    return consultar(
        "SELECT * FROM atendimento_eventos WHERE atendimento_id = %s ORDER BY id", atendimento_id
    )


# --- Placa -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("entrada", "normalizada"),
    [
        ("ABC1234", "ABC1234"),
        ("abc-1234", "ABC1234"),
        ("ABC1D23", "ABC1D23"),
        ("abc 1d23", "ABC1D23"),
        (" a b c - 1 d 2 3 ", "ABC1D23"),
    ],
)
def test_placas_validas(entrada: str, normalizada: str) -> None:
    assert normalizar_placa(entrada) == normalizada


@pytest.mark.parametrize(
    "entrada", ["", "AB1234", "ABCD123", "ABC12345", "1BC1234", "ABC1DD3", "ABC.1234", "ÁBC1234"]
)
def test_placas_invalidas(entrada: str) -> None:
    with pytest.raises(ValueError, match="placa válida"):
        normalizar_placa(entrada)


def test_placa_invalida_da_422_no_campo(cliente: TestClient, pessoas: dict[str, int]) -> None:
    resposta = como(cliente, "ana").post(API, json=agendamento(placa="AB-12"))

    assert resposta.status_code == 422
    assert resposta.json()["erro"]["detalhes"][0]["campo"] == "body.placa"


# --- Agendamento pelo cliente ------------------------------------------------------------


def test_cliente_agenda_com_os_dados_da_conta(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    criado = agendar(como(cliente, "ana"))

    assert criado["status"] == "agendado"
    assert criado["origem"] == "app"
    assert criado["nome_cliente"] == "Ana Souza"
    assert criado["celular"] == "+5581999999999"
    assert criado["placa"] == "ABC1D23"
    assert criado["data_agendada"] == AMANHA
    assert criado["horario_agendado"] == "10:00"
    assert criado["agendado_para"] == "2027-03-11T13:00:00+00:00"  # 10:00 em Recife
    # Cópia do serviço no momento (o cliente vê o preço; D16 só esconde do operador).
    assert (criado["servico_nome"], criado["preco_centavos"], criado["duracao_min"]) == (
        "Lavagem simples",
        3000,
        30,
    )
    [linha] = consultar("SELECT criado_por_id, usuario_id FROM atendimentos")
    assert (linha["criado_por_id"], linha["usuario_id"]) == (pessoas["ana"], pessoas["ana"])
    [evento] = eventos(consultar, criado["id"])
    assert (evento["tipo"], evento["status_de"], evento["status_para"]) == (
        "criado",
        None,
        "agendado",
    )
    assert evento["usuario_id"] == pessoas["ana"]


@pytest.mark.parametrize(
    ("mudancas", "codigo"),
    [
        ({"data": "2027-03-10", "horario": "09:00"}, "fora_da_janela"),  # menos de 30 min
        ({"data": "2027-03-10", "horario": "08:00"}, "fora_da_janela"),  # já passou
        ({"data": "2027-04-10"}, "fora_da_janela"),  # além do horizonte
        ({"data": "2027-03-14"}, "fora_do_funcionamento"),  # domingo
        ({"horario": "10:15"}, "fora_do_funcionamento"),  # fora da grade
        ({"horario": "18:00"}, "fora_do_funcionamento"),
    ],
)
def test_agendamento_fora_da_janela_ou_do_funcionamento(
    cliente: TestClient, pessoas: dict[str, int], mudancas: dict[str, str], codigo: str
) -> None:
    resposta = como(cliente, "ana").post(API, json=agendamento(**mudancas))

    assert resposta.status_code == 422
    assert erro(resposta) == codigo


def test_servico_inexistente_ou_inativo_da_422(
    cliente: TestClient, pessoas: dict[str, int], banco_temporario: str
) -> None:
    con = conectar_banco(banco_temporario)
    with con:
        con.execute("UPDATE servicos SET ativo = FALSE WHERE id = 3")
    con.close()
    http = como(cliente, "ana")

    for servico_id in (3, 99):
        resposta = http.post(API, json=agendamento(servico_id=servico_id))
        assert resposta.status_code == 422
        assert resposta.json()["erro"]["detalhes"][0]["campo"] == "body.servico_id"


def test_horario_lotado(
    cliente: TestClient, pessoas: dict[str, int], configurar: Callable[..., None]
) -> None:
    configurar(vagas="1")
    agendar(como(cliente, "ana"))

    resposta = como(cliente, "bia").post(API, json=agendamento(placa="BBB2222"))

    assert resposta.status_code == 409
    assert erro(resposta) == "horario_lotado"
    grade = cliente.get("/api/v1/horarios-disponiveis", params={"data": AMANHA}).json()
    assert {"horario": "10:00", "vagas_livres": 0} in grade["horarios"]


def test_horario_lotado_com_duas_requisicoes_simultaneas(
    cliente: TestClient, pessoas: dict[str, int], configurar: Callable[..., None]
) -> None:
    """Duas pessoas pela última vaga ao mesmo tempo: a trava de escrita deixa só uma entrar."""
    configurar(vagas="1")
    app = cliente.app
    ana, bia = TestClient(app), TestClient(app)  # cada um com o próprio cookie
    como(ana, "ana")
    como(bia, "bia")
    largada = threading.Barrier(2)

    def tentar(http: TestClient, placa: str) -> int:
        largada.wait()
        return http.post(API, json=agendamento(placa=placa)).status_code

    with ThreadPoolExecutor(max_workers=2) as grupo:
        resultados = sorted(
            grupo.map(tentar, [ana, bia], ["AAA1111", "BBB2222"])  # type: ignore[arg-type]
        )

    assert resultados == [201, 409]
    lista = como(cliente, "operador").get(API, params={"data": AMANHA}).json()["itens"]
    assert len(lista) == 1


def test_p2_um_pedido_ativo_por_conta(cliente: TestClient, pessoas: dict[str, int]) -> None:
    http = como(cliente, "ana")
    agendar(http)

    resposta = http.post(API, json=agendamento(placa="OUT1234", horario="11:00"))

    assert resposta.status_code == 409
    assert erro(resposta) == "pedido_ativo"


def test_p2_um_atendimento_ativo_por_placa(cliente: TestClient, pessoas: dict[str, int]) -> None:
    agendar(como(cliente, "ana"))

    resposta = como(cliente, "bia").post(API, json=agendamento(placa="ABC-1D23", horario="11:00"))

    assert resposta.status_code == 409
    assert erro(resposta) == "placa_ativa"


def test_p2_libera_depois_de_cancelar(cliente: TestClient, pessoas: dict[str, int]) -> None:
    http = como(cliente, "ana")
    primeiro = agendar(http)
    assert status(http, primeiro["id"], "cancelado").status_code == 200

    segundo = agendar(http)

    assert segundo["id"] != primeiro["id"]


# --- Consentimento do WhatsApp (seção 5.1) -----------------------------------------------


def _consentimento(consultar: Consultar, usuario_id: int) -> tuple[bool, str | None]:
    [linha] = consultar(
        "SELECT whatsapp_consentimento, whatsapp_consentimento_em FROM usuarios WHERE id = %s",
        usuario_id,
    )
    return linha["whatsapp_consentimento"], linha["whatsapp_consentimento_em"]


def test_avisar_whatsapp_true_grava_o_consentimento(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    criado = agendar(como(cliente, "ana"), avisar_whatsapp=True)

    consentiu, em = _consentimento(consultar, pessoas["ana"])
    assert consentiu == 1
    assert em is not None
    assert criado["whatsapp_consentimento"] is True
    assert cliente.get("/api/v1/usuarios/eu").json()["whatsapp_consentimento"] is True


def test_sem_avisar_whatsapp_nao_consente(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    criado = agendar(como(cliente, "ana"))  # avisar_whatsapp ausente = false

    assert _consentimento(consultar, pessoas["ana"]) == (0, None)
    assert criado["whatsapp_consentimento"] is False


def test_avisar_whatsapp_false_nunca_remove_o_consentimento(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    http = como(cliente, "ana")
    assert http.patch("/api/v1/usuarios/eu", json={"whatsapp_consentimento": True}).is_success
    antes = _consentimento(consultar, pessoas["ana"])

    criado = agendar(http, avisar_whatsapp=False)

    assert _consentimento(consultar, pessoas["ana"]) == antes
    assert antes[0] is True
    assert criado["whatsapp_consentimento"] is True  # cópia do que a conta tem


def test_agendamento_recusado_nao_grava_o_consentimento(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    resposta = como(cliente, "ana").post(
        API, json=agendamento(data="2027-03-14", avisar_whatsapp=True)
    )

    assert resposta.status_code == 422
    assert _consentimento(consultar, pessoas["ana"]) == (0, None)


# --- Listar e ver ------------------------------------------------------------------------


def test_cliente_ve_so_os_seus_o_mais_recente_primeiro(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    http = como(cliente, "ana")
    antigo = agendar(http)
    status(http, antigo["id"], "cancelado")
    relogio.avancar(5)
    novo = agendar(http, horario="11:00")
    da_bia = agendar(como(cliente, "bia"), placa="BIA2B22")

    como(cliente, "ana")
    itens = cliente.get(API).json()["itens"]
    ativos = cliente.get(API, params={"ativo": "true"}).json()["itens"]

    assert [item["id"] for item in itens] == [novo["id"], antigo["id"]]
    assert [item["id"] for item in ativos] == [novo["id"]]
    assert cliente.get(f"{API}/{novo['id']}").status_code == 200
    resposta = cliente.get(f"{API}/{da_bia['id']}")
    assert resposta.status_code == 404
    assert erro(resposta) == "nao_encontrado"


def test_cliente_nao_filtra_os_atendimentos_dos_outros(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    agendar(como(cliente, "bia"))

    itens = como(cliente, "ana").get(API, params={"data": AMANHA}).json()["itens"]

    assert itens == []


def test_operador_filtra_por_data_e_status_e_nao_ve_o_preco(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    amanha = agendar(como(cliente, "ana"))
    outro_dia = agendar(como(cliente, "bia"), data="2027-03-12", placa="BIA2B22")
    op = como(cliente, "operador")
    no_balcao = op.post(API, json=balcao()).json()

    do_dia = op.get(API, params={"data": AMANHA}).json()["itens"]
    hoje = op.get(API, params={"data": "2027-03-10", "status": "aguardando"}).json()["itens"]
    dois = op.get(API, params=[("status", "agendado"), ("status", "aguardando")]).json()["itens"]

    assert [item["id"] for item in do_dia] == [amanha["id"]]
    assert [item["id"] for item in hoje] == [no_balcao["id"]]
    assert {item["id"] for item in dois} == {amanha["id"], outro_dia["id"], no_balcao["id"]}
    assert all(item["preco_centavos"] is None for item in dois)
    assert como(cliente, "admin").get(API).json()["itens"][0]["preco_centavos"] is not None


# --- Remarcar ----------------------------------------------------------------------------


def test_remarcar_muda_data_e_horario(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    http = como(cliente, "ana")
    criado = agendar(http)

    resposta = http.patch(f"{API}/{criado['id']}", json={"data": "2027-03-12", "horario": "15:30"})

    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert (corpo["data_agendada"], corpo["horario_agendado"]) == ("2027-03-12", "15:30")
    assert corpo["agendado_para"] == "2027-03-12T18:30:00+00:00"
    ultimo = eventos(consultar, criado["id"])[-1]
    assert ultimo["tipo"] == "remarcado"
    assert ultimo["detalhe"] == {"de": f"{AMANHA} 10:00", "para": "2027-03-12 15:30"}


def test_remarcar_valida_janela_funcionamento_e_capacidade(
    cliente: TestClient, pessoas: dict[str, int], configurar: Callable[..., None]
) -> None:
    configurar(vagas="1")
    agendar(como(cliente, "bia"), placa="BIA2B22", horario="11:00")
    http = como(cliente, "ana")
    criado = agendar(http)
    url = f"{API}/{criado['id']}"

    casos = [
        ({"data": AMANHA, "horario": "11:00"}, 409, "horario_lotado"),
        ({"data": "2027-03-14", "horario": "10:00"}, 422, "fora_do_funcionamento"),
        ({"data": "2027-03-10", "horario": "09:00"}, 422, "fora_da_janela"),
    ]
    for corpo, codigo_http, codigo in casos:
        resposta = http.patch(url, json=corpo)
        assert (resposta.status_code, erro(resposta)) == (codigo_http, codigo), corpo

    # O próprio horário não conta contra ele mesmo (vagas = 1).
    assert http.patch(url, json={"data": AMANHA, "horario": "10:00"}).status_code == 200


def test_remarcar_so_em_agendado(cliente: TestClient, pessoas: dict[str, int]) -> None:
    criado = agendar(como(cliente, "ana"), data="2027-03-10", horario="10:00")
    assert status(como(cliente, "operador"), criado["id"], "aguardando").status_code == 200

    resposta = como(cliente, "ana").patch(
        f"{API}/{criado['id']}", json={"data": AMANHA, "horario": "10:00"}
    )

    assert resposta.status_code == 409
    assert erro(resposta) == "transicao_invalida"


def test_remarcar_e_so_do_cliente_dono(cliente: TestClient, pessoas: dict[str, int]) -> None:
    criado = agendar(como(cliente, "ana"))
    corpo = {"data": "2027-03-12", "horario": "10:00"}

    assert como(cliente, "bia").patch(f"{API}/{criado['id']}", json=corpo).status_code == 404
    resposta = como(cliente, "operador").patch(f"{API}/{criado['id']}", json=corpo)
    assert resposta.status_code == 403
    assert erro(resposta) == "sem_permissao"


# --- Cancelar ----------------------------------------------------------------------------


def test_cliente_cancela_o_proprio_agendado(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    http = como(cliente, "ana")
    criado = agendar(http)

    resposta = status(http, criado["id"], "cancelado")

    assert resposta.status_code == 200
    assert resposta.json()["status"] == "cancelado"
    assert resposta.json()["cancelado_em"] == "2027-03-10T12:00:00+00:00"
    ultimo = eventos(consultar, criado["id"])[-1]
    assert (ultimo["status_de"], ultimo["status_para"], ultimo["usuario_id"]) == (
        "agendado",
        "cancelado",
        pessoas["ana"],
    )


def test_cliente_nao_cancela_o_dos_outros(cliente: TestClient, pessoas: dict[str, int]) -> None:
    criado = agendar(como(cliente, "ana"))

    assert status(como(cliente, "bia"), criado["id"], "cancelado").status_code == 404


def test_cliente_so_cancela_em_agendado(cliente: TestClient, pessoas: dict[str, int]) -> None:
    criado = agendar(como(cliente, "ana"), data="2027-03-10", horario="10:00")
    status(como(cliente, "operador"), criado["id"], "aguardando")

    resposta = status(como(cliente, "ana"), criado["id"], "cancelado")

    assert resposta.status_code == 409
    assert erro(resposta) == "transicao_invalida"


def test_operador_cancela_agendado_e_aguardando(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    agendado = agendar(como(cliente, "ana"))
    op = como(cliente, "operador")
    na_fila = op.post(API, json=balcao()).json()

    assert status(op, agendado["id"], "cancelado").json()["status"] == "cancelado"
    assert status(op, na_fila["id"], "cancelado").json()["status"] == "cancelado"


# --- Check-in ----------------------------------------------------------------------------


def test_check_in_so_no_dia_agendado(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio, consultar: Consultar
) -> None:
    criado = agendar(como(cliente, "ana"))  # amanhã às 10:00
    op = como(cliente, "operador")

    hoje = status(op, criado["id"], "aguardando")
    assert hoje.status_code == 409
    assert erro(hoje) == "fora_do_dia"

    relogio.ir_para("2027-03-11 09:50")
    resposta = status(op, criado["id"], "aguardando")

    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert corpo["status"] == "aguardando"
    assert corpo["chegada_em"] == "2027-03-11T12:50:00+00:00"
    ultimo = eventos(consultar, criado["id"])[-1]
    assert (ultimo["status_de"], ultimo["status_para"], ultimo["usuario_id"]) == (
        "agendado",
        "aguardando",
        pessoas["operador"],
    )


def test_admin_tambem_faz_check_in(cliente: TestClient, pessoas: dict[str, int]) -> None:
    criado = agendar(como(cliente, "ana"), data="2027-03-10", horario="10:00")

    resposta = status(como(cliente, "admin"), criado["id"], "aguardando")

    assert resposta.status_code == 200


def _concluir_na_mao(banco: str, atendimento_id: int) -> None:
    """A conclusão entra no PR da fila; aqui ela é simulada direto no banco."""
    con = conectar_banco(banco)
    with con:
        con.execute(
            "UPDATE atendimentos SET status = 'entregue', iniciado_em = chegada_em, "
            "concluido_em = chegada_em, entregue_em = chegada_em, forma_pagamento = 'pix' "
            "WHERE id = %s",
            (atendimento_id,),
        )
    con.close()


def test_cliente_novo_calculado_no_check_in_pela_conta(
    cliente: TestClient, pessoas: dict[str, int], banco_temporario: str
) -> None:
    primeiro = agendar(como(cliente, "ana"), data="2027-03-10", horario="10:00")
    novo = status(como(cliente, "operador"), primeiro["id"], "aguardando").json()
    assert novo["cliente_novo"] is True
    assert primeiro["cliente_novo"] is None  # só existe depois do check-in

    _concluir_na_mao(banco_temporario, primeiro["id"])
    # Outra placa, mesma conta: continua sendo cliente antigo.
    segundo = agendar(como(cliente, "ana"), data="2027-03-10", horario="11:00", placa="NOV1234")
    retorno = status(como(cliente, "operador"), segundo["id"], "aguardando").json()

    assert retorno["cliente_novo"] is False


def test_balcao_entra_direto_em_aguardando(
    cliente: TestClient, pessoas: dict[str, int], consultar: Consultar
) -> None:
    resposta = como(cliente, "operador").post(
        API, json=balcao(celular="(81) 98888-7777", consentimento_whatsapp=True, placa="xyz-9876")
    )

    assert resposta.status_code == 201, resposta.text
    corpo = resposta.json()
    assert corpo["origem"] == "balcao"
    assert corpo["status"] == "aguardando"
    assert corpo["chegada_em"] == "2027-03-10T12:00:00+00:00"
    assert corpo["data_agendada"] == "2027-03-10"
    assert corpo["horario_agendado"] is None
    assert corpo["cliente_novo"] is True
    assert corpo["celular"] == "+5581988887777"
    assert corpo["whatsapp_consentimento"] is True
    assert corpo["servico_nome"] == "Lavagem completa"
    [linha] = consultar("SELECT usuario_id, criado_por_id FROM atendimentos")
    assert (linha["usuario_id"], linha["criado_por_id"]) == (None, pessoas["operador"])
    [evento] = eventos(consultar, corpo["id"])
    assert (evento["tipo"], evento["status_para"]) == ("criado", "aguardando")


def test_balcao_sem_celular_e_sem_consentimento_por_padrao(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    corpo = como(cliente, "admin").post(API, json=balcao()).json()

    assert (corpo["celular"], corpo["whatsapp_consentimento"]) == (None, False)


def test_balcao_consentimento_sem_celular_da_422(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    resposta = como(cliente, "operador").post(API, json=balcao(consentimento_whatsapp=True))

    assert resposta.status_code == 422


def test_balcao_respeita_a_p2_da_placa(cliente: TestClient, pessoas: dict[str, int]) -> None:
    agendar(como(cliente, "ana"))

    resposta = como(cliente, "operador").post(API, json=balcao(placa="ABC1D23"))

    assert resposta.status_code == 409
    assert erro(resposta) == "placa_ativa"


def test_cliente_novo_no_balcao_e_pela_placa(
    cliente: TestClient, pessoas: dict[str, int], banco_temporario: str
) -> None:
    op = como(cliente, "operador")
    primeiro = op.post(API, json=balcao()).json()
    _concluir_na_mao(banco_temporario, primeiro["id"])

    de_volta = op.post(API, json=balcao(nome="Outro Nome")).json()
    outra_placa = op.post(API, json=balcao(placa="NOV9999")).json()

    assert de_volta["cliente_novo"] is False
    assert outra_placa["cliente_novo"] is True


# --- Não compareceu ----------------------------------------------------------------------


def test_nao_compareceu_manual(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio, consultar: Consultar
) -> None:
    criado = agendar(como(cliente, "ana"), data="2027-03-10", horario="10:00")
    relogio.ir_para("2027-03-10 10:05")  # P5: antes de acabar a tolerância de 15 min

    resposta = status(como(cliente, "operador"), criado["id"], "nao_compareceu")

    assert resposta.status_code == 200
    assert resposta.json()["nao_compareceu_em"] == "2027-03-10T13:05:00+00:00"
    ultimo = eventos(consultar, criado["id"])[-1]
    assert ultimo["usuario_id"] == pessoas["operador"]
    assert ultimo["detalhe"] == {"motivo": "manual"}


def test_nao_compareceu_manual_nao_vale_antes_do_horario(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    criado = agendar(como(cliente, "ana"), data="2027-03-10", horario="10:00")
    op = como(cliente, "operador")

    relogio.ir_para("2027-03-10 09:59")
    antes = status(op, criado["id"], "nao_compareceu")
    relogio.ir_para("2027-03-10 10:00")
    na_hora = status(op, criado["id"], "nao_compareceu")

    assert (antes.status_code, erro(antes)) == (409, "antes_do_horario")
    assert na_hora.status_code == 200


def test_nao_compareceu_manual_so_no_dia(cliente: TestClient, pessoas: dict[str, int]) -> None:
    criado = agendar(como(cliente, "ana"))

    resposta = status(como(cliente, "operador"), criado["id"], "nao_compareceu")

    assert resposta.status_code == 409
    assert erro(resposta) == "fora_do_dia"


def test_nao_compareceu_automatico_depois_da_tolerancia(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio, consultar: Consultar
) -> None:
    criado = agendar(como(cliente, "ana"), data="2027-03-10", horario="10:00")
    op = como(cliente, "operador")

    relogio.ir_para("2027-03-10 10:15")  # exatamente na tolerância: ainda vale
    assert op.get(f"{API}/{criado['id']}").json()["status"] == "agendado"

    relogio.ir_para("2027-03-10 10:16")
    lista = op.get(API, params={"data": "2027-03-10"}).json()["itens"]

    assert lista[0]["status"] == "nao_compareceu"
    assert lista[0]["nao_compareceu_em"] == "2027-03-10T13:16:00+00:00"
    ultimo = eventos(consultar, criado["id"])[-1]
    assert (ultimo["status_de"], ultimo["status_para"], ultimo["usuario_id"]) == (
        "agendado",
        "nao_compareceu",
        None,
    )
    assert ultimo["detalhe"] == {"motivo": "automático"}

    # Idempotente: outras leituras não mudam mais nada nem duplicam o evento.
    op.get(API)
    op.get("/api/v1/horarios-disponiveis", params={"data": "2027-03-10"})
    assert len(eventos(consultar, criado["id"])) == 2


def test_varredura_roda_na_grade_e_libera_a_vaga(
    cliente: TestClient,
    pessoas: dict[str, int],
    relogio: Relogio,
    configurar: Callable[..., None],
    consultar: Consultar,
) -> None:
    configurar(tolerancia_min="0", vagas="1")
    criado = agendar(como(cliente, "ana"), data="2027-03-10", horario="10:00")

    relogio.ir_para("2027-03-10 10:01")
    cliente.get("/api/v1/horarios-disponiveis", params={"data": AMANHA})

    [linha] = consultar("SELECT status FROM atendimentos WHERE id = %s", criado["id"])
    assert linha["status"] == "nao_compareceu"
    # A placa e a conta ficam livres de novo (P2).
    assert agendar(cliente, data=AMANHA)["status"] == "agendado"


def test_varredura_nao_mexe_em_quem_fez_check_in(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    criado = agendar(como(cliente, "ana"), data="2027-03-10", horario="10:00")
    op = como(cliente, "operador")
    status(op, criado["id"], "aguardando")

    relogio.ir_para("2027-03-10 12:00")

    assert op.get(f"{API}/{criado['id']}").json()["status"] == "aguardando"


# --- Transições inválidas, concorrência e permissões -------------------------------------


@pytest.mark.parametrize(
    ("inicial", "destino"),
    [
        ("cancelado", "aguardando"),
        ("cancelado", "cancelado"),
        ("aguardando", "aguardando"),
        ("aguardando", "nao_compareceu"),
        ("aguardando", "em_lavagem"),  # só por POST /fila/proximo (D9)
        ("agendado", "concluido"),
        ("agendado", "entregue"),
    ],
)
def test_transicao_invalida_da_409(
    cliente: TestClient, pessoas: dict[str, int], inicial: str, destino: str
) -> None:
    criado = agendar(como(cliente, "ana"), data="2027-03-10", horario="10:00")
    op = como(cliente, "operador")
    if inicial != "agendado":
        assert status(op, criado["id"], inicial).status_code == 200

    resposta = status(op, criado["id"], destino)

    assert resposta.status_code == 409
    assert erro(resposta) == "transicao_invalida"


def test_status_mudou_quando_a_tela_estava_desatualizada(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    criado = agendar(como(cliente, "ana"), data="2027-03-10", horario="10:00")
    op = como(cliente, "operador")
    assert status(op, criado["id"], "aguardando", status_atual="agendado").status_code == 200

    # Um segundo operador, com a tela ainda mostrando "agendado", toca em "Não compareceu".
    resposta = status(op, criado["id"], "nao_compareceu", status_atual="agendado")

    assert resposta.status_code == 409
    assert erro(resposta) == "status_mudou"


def test_update_e_condicional_ao_status_lido(
    cliente: TestClient, pessoas: dict[str, int], banco_temporario: str
) -> None:
    """Dois operadores leram "agendado"; o primeiro grava, o UPDATE do segundo não acha a linha."""
    criado = agendar(como(cliente, "ana"), data="2027-03-10", horario="10:00")
    agora = datetime(2027, 3, 10, 12, 0, tzinfo=UTC)
    con = conectar_banco(banco_temporario)
    try:
        extras = {"chegada_em": "2027-03-10T12:00:00+00:00", "cliente_novo": True}
        primeiro = repositorio.mudar_status(
            con, criado["id"], de="agendado", para="aguardando", agora=agora, extras=extras
        )
        segundo = repositorio.mudar_status(
            con, criado["id"], de="agendado", para="cancelado", agora=agora
        )
        con.commit()
    finally:
        con.close()

    assert (primeiro, segundo) == (True, False)


@pytest.mark.parametrize("destino", ["aguardando", "nao_compareceu"])
def test_cliente_recebe_403_nas_acoes_de_operador(
    cliente: TestClient, pessoas: dict[str, int], destino: str
) -> None:
    http = como(cliente, "ana")
    criado = agendar(http, data="2027-03-10", horario="10:00")

    resposta = status(http, criado["id"], destino)

    assert resposta.status_code == 403
    assert erro(resposta) == "sem_permissao"


def test_cliente_nao_cadastra_balcao_e_equipe_nao_agenda_pelo_app(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    resposta_cliente = como(cliente, "ana").post(API, json=balcao())
    resposta_operador = como(cliente, "operador").post(API, json=agendamento())

    assert (resposta_cliente.status_code, erro(resposta_cliente)) == (403, "sem_permissao")
    assert (resposta_operador.status_code, erro(resposta_operador)) == (403, "sem_permissao")


def test_corpo_invalido_para_todos_os_papeis_da_422(
    cliente: TestClient, pessoas: dict[str, int]
) -> None:
    resposta = como(cliente, "operador").post(API, json={"nome": "X"})

    assert resposta.status_code == 422
    campos = {d["campo"] for d in resposta.json()["erro"]["detalhes"]}
    assert {"body.nome", "body.placa", "body.modelo", "body.servico_id"} <= campos


def test_atendimentos_exigem_sessao(cliente: TestClient) -> None:
    assert cliente.get(API).status_code == 401
    assert cliente.post(API, json=agendamento()).status_code == 401


def test_tabela_de_transicoes() -> None:
    assert set(TRANSICOES) == {
        ("agendado", "cancelado"),
        ("agendado", "aguardando"),
        ("agendado", "nao_compareceu"),
        ("aguardando", "cancelado"),
        ("aguardando", "agendado"),
        ("em_lavagem", "concluido"),
        ("em_lavagem", "aguardando"),
        ("em_lavagem", "cancelado"),
        ("concluido", "em_lavagem"),
        ("concluido", "entregue"),
        ("entregue", "concluido"),
    }
    # D9: iniciar a lavagem só pelo POST /fila/proximo, nunca pela tabela.
    assert ("aguardando", "em_lavagem") not in TRANSICOES
    assert avaliar("aguardando", "em_lavagem", "operador") is Veredito.INVALIDA
    assert avaliar("agendado", "cancelado", "cliente") is Veredito.PERMITIDA
    assert avaliar("aguardando", "cancelado", "cliente") is Veredito.INVALIDA
    assert avaliar("agendado", "aguardando", "cliente") is Veredito.SEM_PERMISSAO
    assert avaliar("agendado", "aguardando", "admin") is Veredito.PERMITIDA
    assert avaliar("agendado", "concluido", "operador") is Veredito.INVALIDA
    # Concluir é ação da equipe: para o cliente, 403 (antes deste PR ninguém concluía: 409).
    assert avaliar("agendado", "concluido", "cliente") is Veredito.SEM_PERMISSAO


# --- Desfazer o "Chegou" (aguardando → agendado) -----------------------------------------


def _check_in_agora(http: TestClient, relogio: Relogio) -> dict[str, Any]:
    """Ana agendada hoje às 10:00; o operador faz o check-in às 09:50."""
    criado = agendar(como(http, "ana"), data="2027-03-10", horario="10:00")
    relogio.ir_para("2027-03-10 09:50")
    resposta = status(como(http, "operador"), criado["id"], "aguardando")
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def test_desfazer_check_in_dentro_do_prazo(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio, consultar: Consultar
) -> None:
    na_fila = _check_in_agora(cliente, relogio)
    relogio.ir_para("2027-03-10 09:52")  # exatamente 2 minutos: ainda vale

    resposta = status(cliente, na_fila["id"], "agendado", status_atual="aguardando")

    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert corpo["status"] == "agendado"
    assert (corpo["chegada_em"], corpo["cliente_novo"]) == (None, None)
    ultimo = eventos(consultar, na_fila["id"])[-1]
    assert (ultimo["status_de"], ultimo["status_para"], ultimo["usuario_id"]) == (
        "aguardando",
        "agendado",
        pessoas["operador"],
    )
    assert ultimo["detalhe"] == {"motivo": "check-in desfeito"}
    # Volta para a agenda e pode fazer o check-in de novo.
    assert status(cliente, na_fila["id"], "aguardando").status_code == 200


def test_desfazer_depois_de_2_minutos_da_409(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    na_fila = _check_in_agora(cliente, relogio)
    relogio.ir_para("2027-03-10 09:52:01")  # 2 min e 1 s depois do check-in

    resposta = status(cliente, na_fila["id"], "agendado")

    assert resposta.status_code == 409
    assert erro(resposta) == "desfazer_indisponivel"
    assert "2 minutos" in resposta.json()["erro"]["mensagem"]


def test_desfazer_depois_de_iniciar_da_409(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    na_fila = _check_in_agora(cliente, relogio)
    assert cliente.post("/api/v1/fila/proximo", json={}).status_code == 200

    resposta = status(cliente, na_fila["id"], "agendado")

    assert resposta.status_code == 409
    assert erro(resposta) == "desfazer_indisponivel"


def test_desfazer_no_balcao_da_409(cliente: TestClient, pessoas: dict[str, int]) -> None:
    op = como(cliente, "operador")
    no_balcao = op.post(API, json=balcao()).json()

    resposta = status(op, no_balcao["id"], "agendado")

    assert resposta.status_code == 409
    assert erro(resposta) == "desfazer_indisponivel"
    assert "balcão" in resposta.json()["erro"]["mensagem"]


def test_cliente_nao_desfaz_check_in(
    cliente: TestClient, pessoas: dict[str, int], relogio: Relogio
) -> None:
    na_fila = _check_in_agora(cliente, relogio)

    resposta = status(como(cliente, "ana"), na_fila["id"], "agendado")

    assert resposta.status_code == 403
    assert erro(resposta) == "sem_permissao"
