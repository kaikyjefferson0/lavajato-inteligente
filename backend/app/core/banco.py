"""Conexão com o banco: SQLite local (desenvolvimento e testes) ou Turso (produção).

Com TURSO_DATABASE_URL e TURSO_AUTH_TOKEN preenchidas, a conexão vai para o Turso pelo
driver turso_serverless (HTTP, síncrono). Sem elas, abre o arquivo SQLITE_PATH com o sqlite3.

Nos dois modos o resto do código vê a mesma interface do sqlite3: placeholders `?`,
linhas por nome (`linha["coluna"]`, `dict(linha)`), `lastrowid`, `rowcount`,
`with conexao:` (commit no sucesso, rollback no erro) e erros do tipo `sqlite3.Error`.
No Turso isso é garantido pelo adaptador `ConexaoTurso`.

Cada requisição abre e fecha a própria conexão (`get_conexao`): nenhuma conexão é
compartilhada entre requisições ou threads.

Este módulo NUNCA cria tabelas: isso é feito na subida por `migracoes.executar_migracoes`.
"""

import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager, suppress
from typing import Any

import turso_serverless

from app.core.config import settings


@contextmanager
def _erros_como_sqlite3() -> Iterator[None]:
    """Converte os erros do driver do Turso nos equivalentes do sqlite3.

    Assim o tratador de erros (sqlite3.Error -> 500) e o /health/db (-> 503) funcionam
    igual nos dois modos. RuntimeError cobre as falhas de rede e protocolo do driver
    (ProtocolError e ServerError herdam dele).
    """
    try:
        yield
    except turso_serverless.IntegrityError as erro:
        raise sqlite3.IntegrityError(str(erro)) from erro
    except turso_serverless.ProgrammingError as erro:
        raise sqlite3.ProgrammingError(str(erro)) from erro
    except (turso_serverless.Error, RuntimeError) as erro:
        raise sqlite3.OperationalError(str(erro)) from erro


class Linha:
    """Linha lida do Turso com o mesmo acesso do sqlite3.Row.

    Aceita linha["coluna"] (sem diferenciar maiúsculas), linha[0], dict(linha), keys(),
    len() e desempacotamento.
    """

    __slots__ = ("_colunas", "_indices", "_valores")

    def __init__(
        self, colunas: tuple[str, ...], indices: dict[str, int], valores: Sequence[Any]
    ) -> None:
        self._colunas = colunas
        self._indices = indices
        self._valores = tuple(valores)

    def keys(self) -> list[str]:
        return list(self._colunas)

    def __getitem__(self, chave: int | str | slice) -> Any:
        if isinstance(chave, str):
            try:
                return self._valores[self._indices[chave.lower()]]
            except KeyError:
                raise IndexError("No item with that key") from None
        return self._valores[chave]

    def __iter__(self) -> Iterator[Any]:
        return iter(self._valores)

    def __len__(self) -> int:
        return len(self._valores)

    def __eq__(self, outra: object) -> bool:
        if not isinstance(outra, Linha):
            return NotImplemented
        return self._colunas == outra._colunas and self._valores == outra._valores

    def __hash__(self) -> int:
        return hash((self._colunas, self._valores))

    def __repr__(self) -> str:
        return f"Linha({dict(zip(self._colunas, self._valores, strict=True))!r})"


class CursorTurso:
    """Cursor do Turso que devolve Linha (acesso por nome) e erros do sqlite3."""

    def __init__(self, cursor: Any) -> None:
        self._cursor = cursor
        self._colunas: tuple[str, ...] = tuple(coluna[0] for coluna in (cursor.description or ()))
        self._indices: dict[str, int] = {}
        for posicao, nome in enumerate(self._colunas):
            # Nome repetido: vale a primeira coluna, como no sqlite3.Row.
            self._indices.setdefault(nome.lower(), posicao)

    @property
    def lastrowid(self) -> int | None:
        return self._cursor.lastrowid

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    @property
    def description(self) -> Any:
        return self._cursor.description

    def _para_linha(self, valores: Sequence[Any]) -> Linha:
        return Linha(self._colunas, self._indices, valores)

    def fetchone(self) -> Linha | None:
        with _erros_como_sqlite3():
            valores = self._cursor.fetchone()
        return None if valores is None else self._para_linha(valores)

    def fetchall(self) -> list[Linha]:
        with _erros_como_sqlite3():
            todas = self._cursor.fetchall()
        return [self._para_linha(valores) for valores in todas]

    def __iter__(self) -> Iterator[Linha]:
        return iter(self.fetchall())


class ConexaoTurso:
    """Conexão com o Turso com a parte do sqlite3.Connection que o projeto usa."""

    def __init__(self, conexao: Any) -> None:
        self._conexao = conexao

    def execute(self, sql: str, parametros: Sequence[Any] = ()) -> CursorTurso:
        with _erros_como_sqlite3():
            return CursorTurso(self._conexao.execute(sql, parametros))

    def executemany(self, sql: str, sequencia: Iterable[Sequence[Any]]) -> CursorTurso:
        with _erros_como_sqlite3():
            return CursorTurso(self._conexao.executemany(sql, sequencia))

    def commit(self) -> None:
        with _erros_como_sqlite3():
            self._conexao.commit()

    def rollback(self) -> None:
        with _erros_como_sqlite3():
            self._conexao.rollback()

    def close(self) -> None:
        # Fechar descarta no servidor qualquer transação não confirmada.
        with _erros_como_sqlite3():
            self._conexao.close()

    def __enter__(self) -> ConexaoTurso:
        return self

    def __exit__(self, tipo: type[BaseException] | None, *_: object) -> bool:
        """Como o sqlite3: commit se o bloco terminou bem, rollback se falhou."""
        if tipo is None:
            self.commit()
        else:
            # Não esconde o erro original; ao fechar, o servidor descarta a transação.
            with suppress(sqlite3.Error):
                self.rollback()
        return False


type Conexao = sqlite3.Connection | ConexaoTurso


def abrir_conexao_turso() -> ConexaoTurso:
    """Abre uma conexão com o Turso, com foreign keys ligadas."""
    if not settings.usa_turso or settings.TURSO_AUTH_TOKEN is None:
        raise RuntimeError("TURSO_DATABASE_URL e TURSO_AUTH_TOKEN não estão configuradas")
    conexao = ConexaoTurso(
        turso_serverless.connect(
            str(settings.TURSO_DATABASE_URL),
            auth_token=settings.TURSO_AUTH_TOKEN.get_secret_value(),
        )
    )
    try:
        conexao.execute("PRAGMA foreign_keys = ON")
    except BaseException:
        conexao.close()
        raise
    return conexao


def abrir_conexao(*, criar: bool = False) -> Conexao:
    """Abre uma conexão com foreign keys ligadas e linhas acessíveis por nome.

    Usa o Turso se estiver configurado; senão, o arquivo SQLITE_PATH.

    No SQLite, `criar=False` abre com mode=rw: a conexão falha se o arquivo não existir,
    em vez de criar um banco vazio sem as tabelas. Só a subida (migrações) usa `criar=True`.
    """
    if settings.usa_turso:
        return abrir_conexao_turso()
    caminho = settings.SQLITE_PATH
    if criar:
        caminho.parent.mkdir(parents=True, exist_ok=True)
    modo = "rwc" if criar else "rw"
    conexao = sqlite3.connect(f"{caminho.as_uri()}?mode={modo}", uri=True, check_same_thread=False)
    conexao.row_factory = sqlite3.Row
    conexao.execute("PRAGMA foreign_keys = ON")
    return conexao


@contextmanager
def transacao(conexao: Conexao) -> Iterator[None]:
    """Transação comum: commit se o bloco terminar bem, rollback se falhar."""
    with conexao:
        yield


@contextmanager
def transacao_imediata(conexao: Conexao) -> Iterator[None]:
    """Transação com `BEGIN IMMEDIATE`: pega a trava de escrita já no início.

    Use quando uma leitura decide a escrita (ex.: "ocupados < vagas" antes do INSERT): outra
    requisição que tente o mesmo espera a trava, e então já enxerga o que esta gravou.
    Commit no sucesso; rollback em qualquer erro (inclusive ErroApp).
    """
    conexao.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        with suppress(sqlite3.Error):
            conexao.rollback()
        raise
    conexao.commit()


def get_conexao() -> Iterator[Conexao]:
    """Dependência do FastAPI: uma conexão por requisição, fechada no final."""
    conexao = abrir_conexao()
    try:
        yield conexao
    finally:
        conexao.close()
