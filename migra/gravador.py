"""Gravação em lote numa tabela de destino.

- Postgres (driver psycopg 3): usa COPY ... FROM STDIN, o caminho mais rápido.
- Demais bancos: INSERT com executemany (lista de linhas por chamada).
Um commit por lote.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Callable, Iterable, List, Optional, Sequence

from sqlalchemy import MetaData, Table, text
from sqlalchemy.engine import Engine


def normalizar_nome(nome: Optional[str]) -> Optional[str]:
    """Nomes todo em maiúsculas ou minúsculas viram minúsculas, que o
    SQLAlchemy trata como "sem aspas" em qualquer banco (EMP no Oracle = emp
    no Postgres). Nomes com caixa mista são mantidos como estão (com aspas)."""
    if nome is None:
        return None
    return nome.lower() if (nome.isupper() or nome.islower()) else nome


def _conversor(tipo) -> Callable[[Optional[str]], object]:
    """Função que converte texto (vindo de CSV) para o tipo Python da coluna."""
    try:
        py = tipo.python_type
    except NotImplementedError:
        return lambda v: v
    if py is bool:
        return lambda v: None if v is None else v.strip().lower() in ("1", "t", "true", "s", "sim", "y")
    if py is int:
        return lambda v: None if v is None else int(v)
    if py is float:
        return lambda v: None if v is None else float(v.replace(",", "."))
    if py is Decimal:
        return lambda v: None if v is None else Decimal(v.replace(",", "."))
    if py is dt.datetime:
        return lambda v: None if v is None else dt.datetime.fromisoformat(v)
    if py is dt.date:
        return lambda v: None if v is None else dt.datetime.fromisoformat(v).date()
    return lambda v: v


def refletir_tabela(engine: Engine, tabela: str, schema: Optional[str] = None) -> Table:
    return Table(
        normalizar_nome(tabela),
        MetaData(),
        schema=normalizar_nome(schema),
        autoload_with=engine,
    )


class Gravador:
    def __init__(
        self,
        engine: Engine,
        tabela: str,
        colunas_origem: Optional[Sequence[str]] = None,
        schema: Optional[str] = None,
        converter_texto: bool = False,
    ):
        """converter_texto=True: os valores chegam como texto (CSV) e são
        convertidos para o tipo de cada coluna do destino (datas em ISO)."""
        self.engine = engine
        self.tabela = refletir_tabela(engine, tabela, schema)
        mapa = {c.name.lower(): c.name for c in self.tabela.columns}
        if colunas_origem is None:
            colunas_origem = list(mapa.values())
        faltando = [c for c in colunas_origem if c.lower() not in mapa]
        if faltando:
            raise ValueError(
                f"Colunas inexistentes em {self.tabela.fullname}: {', '.join(faltando)}"
            )
        self.colunas: List[str] = [mapa[c.lower()] for c in colunas_origem]
        self._conversores = (
            [_conversor(self.tabela.columns[c].type) for c in self.colunas]
            if converter_texto
            else None
        )
        self.usar_copy = engine.dialect.name == "postgresql" and engine.dialect.driver == "psycopg"
        self.conn = engine.connect()
        prep = engine.dialect.identifier_preparer
        self._nome_sql = prep.format_table(self.tabela)
        self._colunas_sql = ", ".join(prep.quote(c) for c in self.colunas)

    # contexto -------------------------------------------------------------
    def __enter__(self) -> "Gravador":
        return self

    def __exit__(self, tipo, *_):
        if tipo is not None:
            self.conn.rollback()
        self.conn.close()

    # operações ------------------------------------------------------------
    def truncar(self) -> None:
        if self.engine.dialect.name == "sqlite":
            sql = f"DELETE FROM {self._nome_sql}"
        else:
            sql = f"TRUNCATE TABLE {self._nome_sql}"
        self.conn.execute(text(sql))
        self.conn.commit()

    def gravar(self, linhas: Iterable[Sequence]) -> int:
        linhas = list(linhas)
        if not linhas:
            return 0
        if self._conversores:
            conv = self._conversores
            linhas = [tuple(f(v) for f, v in zip(conv, linha)) for linha in linhas]
        if self.usar_copy:
            self._gravar_copy(linhas)
        else:
            self.conn.execute(
                self.tabela.insert(),
                [dict(zip(self.colunas, linha)) for linha in linhas],
            )
            self.conn.commit()
        return len(linhas)

    def _gravar_copy(self, linhas: List[Sequence]) -> None:
        bruta = self.conn.connection.dbapi_connection
        sql = f"COPY {self._nome_sql} ({self._colunas_sql}) FROM STDIN"
        try:
            with bruta.cursor() as cur:
                with cur.copy(sql) as copia:
                    for linha in linhas:
                        copia.write_row(linha)
            bruta.commit()
        except Exception:
            bruta.rollback()
            raise
