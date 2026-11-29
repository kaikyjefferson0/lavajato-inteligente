"""Textos do bot (`config/mensagens-bot.json`, seção 13): carga validada na subida e montagem.

- O arquivo tem SOMENTE as chaves de `TIPOS_DO_BOT`. Chave faltando, chave a mais, valor que não é
  texto ou variável fora de `VARIAVEIS` → `ErroMensagensBot`, e a API não sobe.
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

type TipoDoBot = Literal["iniciou", "concluiu"]
TIPOS_DO_BOT: tuple[TipoDoBot, ...] = ("iniciou", "concluiu")

VARIAVEIS: frozenset[str] = frozenset(
    {"nome", "placa", "modelo", "tipo_lavagem", "valor", "previsao", "pix"}
)

# Qualquer {palavra}: as permitidas são trocadas; as outras derrubam a carga do arquivo.
_VARIAVEL = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_ESPACOS = re.compile(r"[ \t]{2,}")


class ErroMensagensBot(Exception):
    """O arquivo de mensagens está errado. A mensagem diz o arquivo e o que corrigir."""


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
            desconhecidas = sorted({v for v in _VARIAVEL.findall(texto) if v not in VARIAVEIS})
            if desconhecidas:
                problemas.append(
                    f"{tipo!r} usa a variável desconhecida "
                    f"{', '.join('{' + v + '}' for v in desconhecidas)} "
                    f"(permitidas: {' '.join('{' + v + '}' for v in sorted(VARIAVEIS))})"
                )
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


def montar(texto: str, valores: dict[str, str]) -> str:
    """Troca as variáveis permitidas pelos valores (as ausentes ficam vazias) e limpa as sobras."""
    linhas: list[str] = []
    for linha in texto.split("\n"):
        tinha_variavel = bool(_VARIAVEL.search(linha))
        montada = _VARIAVEL.sub(
            lambda m: valores.get(m.group(1), "") if m.group(1) in VARIAVEIS else m.group(0),
            linha,
        )
        montada = _ESPACOS.sub(" ", montada).strip()
        if tinha_variavel and not montada:
            continue  # a linha só tinha variáveis vazias: não fica uma linha em branco
        linhas.append(montada)
    return "\n".join(linhas).strip("\n")
