"""Textos do bot (`config/mensagens-bot.json`, seção 13): carga validada na subida e montagem.

- O arquivo tem SOMENTE as chaves de `TIPOS_DO_BOT`. Chave faltando, chave a mais, valor que não é
  texto ou variável fora das permitidas NAQUELA chave (`VARIAVEIS_POR_TIPO`) → `ErroMensagensBot`,
  e a API não sobe.
- A entrega tem variáveis próprias: só dados do carro e as datas. Valor, PIX e previsão ficam de
  fora dela (a mensagem de agradecimento nunca fala de dinheiro).
- A montagem troca por regex só as variáveis permitidas. Nada de `str.format`: um "{" solto no
  texto (ou um "{palavra}" que não é variável) fica como está, em vez de quebrar.
- Variável vazia não deixa sobra: espaços duplicados viram um, a linha perde os espaços das pontas
  e uma linha que só tinha variáveis vazias some.

Regra pura: sem banco e sem FastAPI.
"""

import json
import re
from pathlib import Path
from typing import Literal

type TipoDoBot = Literal["iniciou", "concluiu", "entrega"]
TIPOS_DO_BOT: tuple[TipoDoBot, ...] = ("iniciou", "concluiu", "entrega")

# {link}: a página pública de acompanhamento; {hora}: a hora da conclusão (HH:MM, Recife).
VARIAVEIS_DO_ANDAMENTO: frozenset[str] = frozenset(
    {"nome", "placa", "modelo", "tipo_lavagem", "valor", "previsao", "pix", "link", "hora"}
)
VARIAVEIS_DA_ENTREGA: frozenset[str] = frozenset(
    {"nome", "modelo", "placa", "tipo_lavagem", "data_entrada", "data_saida"}
)
VARIAVEIS_POR_TIPO: dict[TipoDoBot, frozenset[str]] = {
    "iniciou": VARIAVEIS_DO_ANDAMENTO,
    "concluiu": VARIAVEIS_DO_ANDAMENTO,
    "entrega": VARIAVEIS_DA_ENTREGA,
}
# Todas as que existem em alguma chave: as outras são "desconhecidas".
VARIAVEIS: frozenset[str] = VARIAVEIS_DO_ANDAMENTO | VARIAVEIS_DA_ENTREGA

# Qualquer {palavra}: as permitidas são trocadas; as outras derrubam a carga do arquivo.
_VARIAVEL = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_ESPACOS = re.compile(r"[ \t]{2,}")


class ErroMensagensBot(Exception):
    """O arquivo de mensagens está errado. A mensagem diz o arquivo e o que corrigir."""


def _lista(variaveis: frozenset[str] | set[str]) -> str:
    return " ".join("{" + v + "}" for v in sorted(variaveis))


def _problemas_de_variaveis(tipo: TipoDoBot, texto: str) -> list[str]:
    usadas = set(_VARIAVEL.findall(texto))
    permitidas = VARIAVEIS_POR_TIPO[tipo]
    problemas: list[str] = []
    desconhecidas = usadas - VARIAVEIS
    if desconhecidas:
        problemas.append(
            f"{tipo!r} usa a variável desconhecida {_lista(desconhecidas)} "
            f"(permitidas em {tipo!r}: {_lista(permitidas)})"
        )
    de_outra_chave = (usadas & VARIAVEIS) - permitidas
    if de_outra_chave:
        problemas.append(
            f"{tipo!r} não pode usar {_lista(de_outra_chave)}"
            + (
                " (a mensagem de entrega não fala de valor, PIX nem previsão)"
                if tipo == "entrega"
                else ""
            )
            + f"; permitidas em {tipo!r}: {_lista(permitidas)}"
        )
    return problemas


def validar_textos(dados: object, origem: str = "mensagens-bot.json") -> dict[TipoDoBot, str]:
    if not isinstance(dados, dict):
        raise ErroMensagensBot(f"{origem}: o arquivo precisa ser um objeto JSON {{...}}")
    faltando = [tipo for tipo in TIPOS_DO_BOT if tipo not in dados]
    sobrando = sorted(str(chave) for chave in dados if chave not in TIPOS_DO_BOT)
    problemas: list[str] = []
    if faltando:
        problemas.append(f"falta a chave {', '.join(repr(c) for c in faltando)}")
    if sobrando:
        problemas.append(
            f"chave não usada {', '.join(repr(c) for c in sobrando)} "
            f"(só valem {', '.join(repr(c) for c in TIPOS_DO_BOT)})"
        )
    for tipo in TIPOS_DO_BOT:
        texto = dados.get(tipo)
        if tipo in dados and (not isinstance(texto, str) or not texto.strip()):
            problemas.append(f"{tipo!r} precisa ser um texto não vazio")
            continue
        if isinstance(texto, str):
            problemas.extend(_problemas_de_variaveis(tipo, texto))
    if problemas:
        raise ErroMensagensBot(f"{origem}: " + "; ".join(problemas))
    return {tipo: dados[tipo] for tipo in TIPOS_DO_BOT}


def carregar_textos(caminho: Path) -> dict[TipoDoBot, str]:
    """Lê (UTF-8) e valida o arquivo. Qualquer problema vira `ErroMensagensBot`."""
    try:
        conteudo = caminho.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ErroMensagensBot(f"Arquivo de mensagens do bot não encontrado: {caminho}") from None
    except (OSError, UnicodeDecodeError) as erro:
        raise ErroMensagensBot(f"Não deu para ler {caminho} em UTF-8: {erro}") from None
    try:
        dados = json.loads(conteudo)
    except json.JSONDecodeError as erro:
        raise ErroMensagensBot(
            f"{caminho}: JSON inválido na linha {erro.lineno}, coluna {erro.colno}: {erro.msg}"
        ) from None
    return validar_textos(dados, str(caminho))


def usa_variavel(texto: str, variavel: str) -> bool:
    return variavel in _VARIAVEL.findall(texto)


def montar(
    texto: str, valores: dict[str, str], permitidas: frozenset[str] = VARIAVEIS_DO_ANDAMENTO
) -> str:
    """Troca as variáveis `permitidas` pelos valores (as ausentes ficam vazias) e limpa as sobras.
    Qualquer outra `{palavra}` fica como está."""
    linhas: list[str] = []
    for linha in texto.split("\n"):
        tinha_variavel = bool(_VARIAVEL.search(linha))
        montada = _VARIAVEL.sub(
            lambda m: valores.get(m.group(1), "") if m.group(1) in permitidas else m.group(0),
            linha,
        )
        montada = _ESPACOS.sub(" ", montada).strip()
        if tinha_variavel and not montada:
            continue  # a linha só tinha variáveis vazias: não fica uma linha em branco
        linhas.append(montada)
    return "\n".join(linhas).strip("\n")
