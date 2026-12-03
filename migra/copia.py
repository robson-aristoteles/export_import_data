"""Cópia de dados entre dois perfis (servidores) em streaming e em lote."""
from __future__ import annotations

import time
from typing import Optional

from sqlalchemy import Column, MetaData, String, Table, Text, select, text
from sqlalchemy.engine import Engine
from tqdm.auto import tqdm

from .config import criar_engine
from .gravador import Gravador, normalizar_nome, refletir_tabela

LOTE_PADRAO = 10_000


def _tipo_generico(tipo, dialeto_destino: str):
    """Converte o tipo da origem num tipo genérico que o destino entende."""
    try:
        generico = tipo.as_generic()
    except NotImplementedError:
        generico = Text()
    if isinstance(generico, String) and generico.length is None and dialeto_destino == "mysql":
        generico = Text()
    return generico


def criar_tabela_destino(
    engine_origem: Engine,
    engine_destino: Engine,
    tabela_origem: str,
    tabela_destino: str,
    schema_origem: Optional[str] = None,
    schema_destino: Optional[str] = None,
) -> Table:
    """Cria no destino uma tabela com as mesmas colunas da origem (se não existir).

    Só colunas, tipos e NOT NULL: chaves, índices e defaults não são copiados.
    """
    origem = refletir_tabela(engine_origem, tabela_origem, schema_origem)
    dialeto = engine_destino.dialect.name
    destino = Table(
        normalizar_nome(tabela_destino),
        MetaData(),
        *[
            Column(normalizar_nome(c.name), _tipo_generico(c.type, dialeto), nullable=c.nullable)
            for c in origem.columns
        ],
        schema=normalizar_nome(schema_destino),
    )
    destino.create(engine_destino, checkfirst=True)
    return destino


def copiar(
    origem: str,
    destino: str,
    tabela_destino: Optional[str] = None,
    *,
    tabela_origem: Optional[str] = None,
    query: Optional[str] = None,
    schema_origem: Optional[str] = None,
    schema_destino: Optional[str] = None,
    lote: int = LOTE_PADRAO,
    truncar: bool = False,
    criar_tabela: bool = False,
    progresso: bool = True,
) -> int:
    """Copia linhas de `origem` para `destino` (nomes de perfis do .env).

    Informe `tabela_origem` OU `query`. As colunas do resultado são casadas
    pelo nome (sem diferenciar maiúsculas) com as da tabela de destino.
    Devolve o número de linhas gravadas.
    """
    if bool(tabela_origem) == bool(query):
        raise ValueError("Informe tabela_origem OU query (apenas um).")
    tabela_destino = tabela_destino or tabela_origem
    if not tabela_destino:
        raise ValueError("Com query, informe tabela_destino.")

    eng_origem = criar_engine(origem)
    eng_destino = criar_engine(destino)

    if criar_tabela:
        if not tabela_origem:
            raise ValueError("criar_tabela só funciona com tabela_origem.")
        criar_tabela_destino(
            eng_origem, eng_destino, tabela_origem, tabela_destino, schema_origem, schema_destino
        )

    if query:
        consulta = text(query)
    else:
        consulta = select(refletir_tabela(eng_origem, tabela_origem, schema_origem))

    inicio = time.time()
    total = 0
    with eng_origem.connect() as conn_origem:
        resultado = conn_origem.execution_options(
            stream_results=True, yield_per=lote
        ).execute(consulta)
        colunas = list(resultado.keys())
        with Gravador(eng_destino, tabela_destino, colunas, schema_destino) as gravador:
            if truncar:
                gravador.truncar()
            barra = tqdm(
                desc=f"{origem} -> {destino}.{tabela_destino}",
                unit=" linhas",
                disable=not progresso,
            )
            for parte in resultado.partitions():
                n = gravador.gravar([tuple(linha) for linha in parte])
                total += n
                barra.update(n)
            barra.close()

    if progresso:
        seg = time.time() - inicio
        taxa = total / seg if seg else 0
        print(f"{total:,} linhas em {seg:.1f}s ({taxa:,.0f} linhas/s)".replace(",", "."))
    return total
